// 多分頁訂閱合併與轉發（SPEC §9.4 B、§15.2）。
// leader 分頁持有 WebSocket，合併所有分頁的需求後取最近活動的 2 檔訂閱，
// 再用 BroadcastChannel 把行情轉發給其他分頁。

import type { Candle, ServerMessage } from './socket'
import { TabLeader, isLeaderMessage, type LeaderMessage } from './tabLeader'

export const CHANNEL_NAME = 'stock-market-heat:realtime'
export const MAX_SYMBOLS_PER_BROWSER = 2
export const WANT_INTERVAL_MS = 1_000
export const WANT_TTL_MS = 3_000
const FULL_RETRY_MS = 30_000

export type RealtimeState = 'live' | 'limited' | 'full' | 'reconnecting' | 'offline'

type DataMessage =
  | { type: 'want'; from: string; symbol: string; lastActiveAt: number }
  | { type: 'relay-snapshot'; symbol: string; candles: Candle[] }
  | { type: 'relay-candle'; symbol: string; candle: Candle }
  | { type: 'relay-status'; symbol: string; state: RealtimeState }
  | { type: 'request-snapshot'; from: string; symbol: string }

export interface ChannelLike {
  postMessage(message: unknown): void
  addEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  removeEventListener(type: 'message', listener: (event: MessageEvent) => void): void
  close(): void
}

export interface SocketLike {
  connected: boolean
  readonly subscribed: string[]
  subscribe(symbol: string): void
  unsubscribe(symbol: string): void
  close(): void
}

export interface Listener {
  snapshot(candles: Candle[]): void
  candle(candle: Candle): void
  state(state: RealtimeState): void
}

export interface CoordinatorEnv {
  channel: ChannelLike | null
  isVisible: () => boolean
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
  createSocket: (onMessage: (m: ServerMessage) => void, onConnection: (connected: boolean) => void) => SocketLike
  random?: () => number
}

interface LocalWant {
  listeners: Set<Listener>
  lastActiveAt: number
}

function newId() {
  return typeof crypto !== 'undefined' && 'randomUUID' in crypto
    ? crypto.randomUUID()
    : `tab-${Date.now()}-${Math.random().toString(16).slice(2)}`
}

export class RealtimeCoordinator {
  readonly tabId = newId()
  private leader: TabLeader | null = null
  private paused = false // 頁面在 bfcache 中：沒有頻道、連線與計時器
  private local = new Map<string, LocalWant>()
  private lastState = new Map<string, RealtimeState>()
  private timer: ReturnType<typeof setInterval> | null = null
  private listeners = new Set<() => void>()
  // 以下只有 leader 使用
  private socket: SocketLike | null = null
  private authed = false
  private remote = new Map<string, { symbol: string; lastActiveAt: number; seenAt: number }>()
  private cache = new Map<string, Map<string, Candle>>()
  private fullUntil = new Map<string, number>()
  private states = new Map<string, RealtimeState>()

  constructor(private env: CoordinatorEnv) {
    this.attachChannel()
  }

  /** 沒有 BroadcastChannel 時不建立 leader：每個分頁各自連線、不限 2 檔 */
  private attachChannel() {
    const channel = this.env.channel
    if (!channel) return
    this.leader = new TabLeader(this.tabId, {
      post: (m) => channel.postMessage(m),
      isVisible: this.env.isVisible,
      storage: this.env.storage,
      random: this.env.random,
    })
    this.leader.onChange(() => this.onLeaderChange())
    channel.addEventListener('message', this.onChannel)
  }

  private detachChannel() {
    // 先停 leader（停止時可能還要送出 leader-release），再關閉頻道
    this.leader?.dispose()
    this.leader = null
    this.env.channel?.removeEventListener('message', this.onChannel)
    this.env.channel?.close()
    this.env.channel = null
  }

  get isOwner() {
    if (this.paused) return false
    return this.leader ? this.leader.isOwner : this.local.size > 0
  }

  get hasOtherOwner() {
    return this.leader?.hasOtherOwner ?? false
  }

  get isSuspended() {
    return this.leader?.suspended ?? false
  }

  /** 狀態（leader 身分）改變時通知，給 Vue 的 ref 用 */
  onChange(listener: () => void) {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  /** 頁面開始看某檔即時資料；回傳取消函式 */
  watch(symbol: string, listener: Listener): () => void {
    let want = this.local.get(symbol)
    if (!want) {
      want = { listeners: new Set(), lastActiveAt: Date.now() }
      this.local.set(symbol, want)
    }
    want.listeners.add(listener)
    listener.state(this.lastState.get(symbol) ?? 'reconnecting')
    this.syncEnabled()
    this.tick()
    return () => {
      want!.listeners.delete(listener)
      if (!want!.listeners.size) {
        this.local.delete(symbol)
        this.lastState.delete(symbol)
      }
      this.syncEnabled()
      this.tick()
    }
  }

  /** 分頁可見性改變 */
  onVisibilityChange() {
    if (this.env.isVisible()) {
      const now = Date.now()
      for (const [symbol, want] of this.local) {
        want.lastActiveAt = now
        // 隱藏期間沒更新畫面，現在一次補齊。要在 request-leader 之前送出：
        // 舊 leader 會先回覆快取，再讓出 leader
        if (this.isOwner) this.deliverSnapshot(symbol)
        else this.post({ type: 'request-snapshot', from: this.tabId, symbol })
      }
    }
    this.leader?.onVisibilityChange()
    if (this.env.isVisible()) this.tick()
  }

  /** 視窗取得焦點（並排的視窗之間切換時不會觸發 visibilitychange）：算作最近活動 */
  onFocus() {
    const now = Date.now()
    for (const want of this.local.values()) want.lastActiveAt = now
    this.tick()
  }

  /** 頁面卸載：釋放所有資源，之後不再使用這個實例 */
  dispose() {
    this.pause()
    this.local.clear()
    this.listeners.clear()
  }

  /**
   * 頁面進入 bfcache（pagehide 且 persisted）：釋放 BroadcastChannel、WebSocket 與計時器，保留目前的訂閱。
   * 若直接 dispose，還原後的頁面會留著已關閉的頻道，即時行情不再更新。
   */
  pause() {
    if (this.paused) return
    this.paused = true
    this.stopTimer()
    this.dropSocket()
    this.detachChannel()
    this.emit()
  }

  /** 從 bfcache 還原（pageshow 且 persisted）：重新開頻道，依目前仍在看的股票重新加入 */
  resume(openChannel: () => ChannelLike | null) {
    if (!this.paused) return
    this.paused = false
    this.env.channel = openChannel()
    this.attachChannel()
    this.syncEnabled()
    // 隱藏期間沒有收到更新：向目前的 leader 要一次快取；沒有 leader 時，由自己的連線補上
    if (this.env.isVisible()) {
      for (const symbol of this.local.keys()) this.post({ type: 'request-snapshot', from: this.tabId, symbol })
    }
  }

  // ---------- 共用 ----------

  private emit() {
    for (const l of this.listeners) l()
  }

  private post(message: DataMessage) {
    this.env.channel?.postMessage(message)
  }

  private syncEnabled() {
    const enabled = this.local.size > 0
    if (this.leader) this.leader.setEnabled(enabled)
    else if (enabled && !this.socket) this.startSocket()
    else if (!enabled) this.dropSocket()
    if (enabled && !this.timer) this.timer = setInterval(() => this.tick(), WANT_INTERVAL_MS)
    if (!enabled) this.stopTimer()
    this.emit()
  }

  private stopTimer() {
    if (this.timer) clearInterval(this.timer)
    this.timer = null
  }

  private setLocalState(symbol: string, state: RealtimeState) {
    const want = this.local.get(symbol)
    if (!want || this.lastState.get(symbol) === state) return
    this.lastState.set(symbol, state)
    for (const l of want.listeners) l.state(state)
  }

  private deliverSnapshot(symbol: string, candles?: Candle[]) {
    const want = this.local.get(symbol)
    const rows = candles ?? this.cachedCandles(symbol)
    if (!want || !rows) return
    for (const l of want.listeners) l.snapshot(rows)
  }

  private deliverCandle(symbol: string, candle: Candle) {
    // 隱藏的分頁不處理高頻更新
    if (!this.env.isVisible()) return
    const want = this.local.get(symbol)
    if (want) for (const l of want.listeners) l.candle(candle)
  }

  private onLeaderChange() {
    if (this.leader?.isOwner) this.startSocket()
    else this.dropSocket()
    this.emit()
    this.tick()
  }

  private tick() {
    if (this.paused) return
    if (this.isOwner) {
      this.recompute()
      return
    }
    // follower：可見時每秒送 want（lastActiveAt 是使用者最後一次切到這個分頁的時間）
    if (!this.env.isVisible()) return
    for (const [symbol, want] of this.local) {
      this.post({ type: 'want', from: this.tabId, symbol, lastActiveAt: want.lastActiveAt })
    }
  }

  private onChannel = (event: MessageEvent) => {
    const data = event.data
    if (isLeaderMessage(data)) {
      this.leader?.handle(data as LeaderMessage)
      return
    }
    const m = data as DataMessage
    if (!m || typeof m !== 'object' || typeof m.type !== 'string') return
    if (this.isOwner) {
      if (m.type === 'want') {
        const isNew = !this.remote.has(`${m.from}|${m.symbol}`)
        this.remote.set(`${m.from}|${m.symbol}`, { symbol: m.symbol, lastActiveAt: m.lastActiveAt, seenAt: Date.now() })
        if (isNew) this.recompute(m.symbol)
      } else if (m.type === 'request-snapshot') {
        const rows = this.cachedCandles(m.symbol)
        if (rows) this.post({ type: 'relay-snapshot', symbol: m.symbol, candles: rows })
        const state = this.states.get(m.symbol)
        if (state) this.post({ type: 'relay-status', symbol: m.symbol, state })
      }
      return
    }
    if (m.type === 'relay-snapshot') {
      if (this.env.isVisible()) this.deliverSnapshot(m.symbol, m.candles)
    } else if (m.type === 'relay-candle') {
      this.deliverCandle(m.symbol, m.candle)
    } else if (m.type === 'relay-status') {
      this.setLocalState(m.symbol, m.state)
    }
  }

  // ---------- leader ----------

  private startSocket() {
    if (this.socket) return
    this.authed = false
    this.remote.clear()
    this.socket = this.env.createSocket(
      (m) => this.onServer(m),
      (connected) => {
        if (!connected) this.authed = false
        this.recompute()
      },
    )
  }

  private dropSocket() {
    this.socket?.close()
    this.socket = null
    this.authed = false
    this.remote.clear()
    this.cache.clear()
    this.states.clear()
    this.fullUntil.clear()
  }

  private cachedCandles(symbol: string): Candle[] | null {
    const rows = this.cache.get(symbol)
    return rows ? [...rows.values()].sort((a, b) => a.time.localeCompare(b.time)) : null
  }

  private onServer(m: ServerMessage) {
    if (m.type === 'status') {
      if (m.symbol) {
        this.publishState(m.symbol, 'offline')
      } else {
        this.authed = m.state === 'authenticated'
        this.recompute()
      }
    } else if (m.type === 'snapshot') {
      this.cache.set(m.symbol, new Map(m.candles.map((c) => [c.time, c])))
      this.post({ type: 'relay-snapshot', symbol: m.symbol, candles: m.candles })
      this.deliverSnapshot(m.symbol, m.candles)
    } else if (m.type === 'candle') {
      const rows = this.cache.get(m.symbol) ?? new Map<string, Candle>()
      // 跨日：伺服器跨日時不會重新推送快照，這裡要自己清掉前一天的 K 線
      const day = m.candle.time.slice(0, 10)
      if ([...rows.keys()].some((t) => t.slice(0, 10) !== day)) rows.clear()
      rows.set(m.candle.time, m.candle)
      this.cache.set(m.symbol, rows)
      this.post({ type: 'relay-candle', symbol: m.symbol, candle: m.candle })
      this.deliverCandle(m.symbol, m.candle)
    } else if (m.type === 'subscription_full') {
      this.fullUntil.set(m.symbol, Date.now() + FULL_RETRY_MS)
      this.socket?.unsubscribe(m.symbol)
      this.publishState(m.symbol, 'full')
    }
  }

  private publishState(symbol: string, state: RealtimeState, force = false) {
    if (!force && this.states.get(symbol) === state) return
    this.states.set(symbol, state)
    this.post({ type: 'relay-status', symbol, state })
    this.setLocalState(symbol, state)
  }

  /** 合併需求：依 lastActiveAt 取前 2 檔訂閱，其餘回覆 limited；不再需要的取消訂閱 */
  private recompute(announce?: string) {
    if (!this.socket) return
    const now = Date.now()
    const demand = new Map<string, number>()
    if (this.env.isVisible() || !this.leader) {
      for (const [symbol, want] of this.local) {
        demand.set(symbol, Math.max(demand.get(symbol) ?? 0, want.lastActiveAt))
      }
    }
    for (const [key, w] of this.remote) {
      if (now - w.seenAt > WANT_TTL_MS) {
        this.remote.delete(key) // 超過 3 秒沒送 want：視為不再需要
        continue
      }
      demand.set(w.symbol, Math.max(demand.get(w.symbol) ?? 0, w.lastActiveAt))
    }

    const ranked = [...demand.entries()].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([s]) => s)
    const limit = this.leader ? MAX_SYMBOLS_PER_BROWSER : Infinity
    const allowed = new Set(ranked.slice(0, limit))

    for (const symbol of this.socket.subscribed) {
      if (!allowed.has(symbol)) {
        this.socket.unsubscribe(symbol)
        this.cache.delete(symbol)
      }
    }
    for (const symbol of [...this.states.keys()]) {
      if (!demand.has(symbol)) this.states.delete(symbol)
    }

    for (const symbol of ranked) {
      let state: RealtimeState
      if (!allowed.has(symbol)) {
        state = 'limited'
      } else if ((this.fullUntil.get(symbol) ?? 0) > now) {
        state = 'full'
      } else {
        this.fullUntil.delete(symbol)
        this.socket.subscribe(symbol)
        state = this.socket.connected && this.authed ? 'live' : 'reconnecting'
      }
      this.publishState(symbol, state, symbol === announce)
    }
  }
}
