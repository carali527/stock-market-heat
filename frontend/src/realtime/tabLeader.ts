// 多分頁 leader 選舉（SPEC §9.4 A、§15.1）。
// 同一個瀏覽器內任何時刻最多只有一個分頁（leader）持有即時 WebSocket。

export const COUNTER_KEY = 'stock-market-heat:realtime:counter'
export const HEARTBEAT_MS = 1_000
export const STALE_MS = 3_000
const CLAIM_DELAY_BASE_MS = 200
const CLAIM_DELAY_JITTER_MS = 200

export interface Term {
  counter: number
  ownerId: string
}

export type LeaderMessageType = 'request-leader' | 'leader-announcement' | 'leader-heartbeat' | 'leader-release'

export interface LeaderMessage {
  type: LeaderMessageType
  from: string
  term?: Term
  /** leader-release 因為 request-leader 而讓出時，指定接手的分頁（發出請求的分頁） */
  to?: string
}

export interface LeaderEnv {
  post: (message: LeaderMessage) => void
  isVisible: () => boolean
  storage?: Pick<Storage, 'getItem' | 'setItem'> | null
  random?: () => number
}

const LEADER_TYPES = new Set<string>(['request-leader', 'leader-announcement', 'leader-heartbeat', 'leader-release'])

export function isLeaderMessage(raw: unknown): raw is LeaderMessage {
  if (!raw || typeof raw !== 'object') return false
  const m = raw as Partial<LeaderMessage>
  if (typeof m.type !== 'string' || !LEADER_TYPES.has(m.type) || typeof m.from !== 'string') return false
  if (m.to !== undefined && typeof m.to !== 'string') return false
  if (m.term === undefined) return true
  return typeof m.term?.counter === 'number' && typeof m.term?.ownerId === 'string'
}

/** counter 大的勝出；相同時用 ownerId 決定，確保結果唯一 */
export function compareTerm(a: Term, b: Term): number {
  if (a.counter !== b.counter) return a.counter - b.counter
  if (a.ownerId === b.ownerId) return 0
  return a.ownerId < b.ownerId ? 1 : -1
}

export class TabLeader {
  role: 'leader' | 'follower' = 'follower'
  term: Term | null = null
  suspended = false
  private enabled = false
  private knownTerm: Term | null = null
  private lastSeenCounter = 0
  private lastHeartbeatAt: number | null = null
  private claimTimer: ReturnType<typeof setTimeout> | null = null
  private heartbeatTimer: ReturnType<typeof setInterval> | null = null
  private staleTimer: ReturnType<typeof setTimeout> | null = null
  private listeners = new Set<() => void>()

  constructor(
    readonly id: string,
    private env: LeaderEnv,
  ) {}

  get isOwner() {
    return this.role === 'leader'
  }

  /** 別的分頁是 leader（自己是 follower，而且知道有 leader） */
  get hasOtherOwner() {
    return this.role !== 'leader' && this.term !== null
  }

  onChange(listener: () => void) {
    this.listeners.add(listener)
    return () => this.listeners.delete(listener)
  }

  private emit() {
    for (const l of this.listeners) l()
  }

  setEnabled(on: boolean) {
    if (on === this.enabled) return
    this.enabled = on
    if (on) this.requestLeadership()
    else this.stop()
  }

  /** 分頁變成可見時呼叫：連線跟著使用者移動 */
  onVisibilityChange() {
    if (!this.env.isVisible()) {
      this.clearClaim()
      return
    }
    if (this.enabled) this.requestLeadership()
  }

  handle(message: LeaderMessage) {
    if (message.from === this.id) return
    if (message.type === 'request-leader') {
      if (this.role !== 'leader') return
      if (this.env.isVisible()) this.suspended = true
      this.release(message.from)
      return
    }
    if (message.type === 'leader-release') {
      // 只處理和目前已知 leader 完全相同的任期；延遲送達的舊訊息直接忽略
      if (!message.term || !this.knownTerm || compareTerm(message.term, this.knownTerm) !== 0) return
      this.lastHeartbeatAt = null
      this.term = null
      this.emit()
      // 因 request-leader 讓出：只有發出請求的分頁爭取，其他可見的分頁維持 suspended、等它的 leader-announcement。
      // 否則其他可見的 follower 會和請求的分頁隨機競爭，連線就不一定跟著使用者移動
      if (message.to !== undefined && message.to !== this.id) return
      this.suspended = false
      if (this.env.isVisible()) this.scheduleClaim()
      return
    }
    // leader-announcement / leader-heartbeat
    if (!message.term) return
    this.remember(message.term)
    this.lastHeartbeatAt = Date.now()
    this.clearClaim()
    if (this.role !== 'leader' || this.term === null) {
      this.becomeFollower()
      return
    }
    // 自己是任期較舊的 leader：退位
    if (compareTerm(message.term, this.term) <= 0) return
    if (this.env.isVisible()) this.suspended = true
    this.becomeFollower()
  }

  dispose() {
    this.stop()
    this.listeners.clear()
  }

  // ---------- 內部 ----------

  private requestLeadership() {
    this.suspended = false
    // 只有可見的分頁可以要求 leader；隱藏的分頁開啟即時功能時先當 follower
    if (!this.env.isVisible()) {
      this.resetStale()
      return
    }
    this.env.post({ type: 'request-leader', from: this.id })
    this.scheduleClaim()
  }

  private remember(term: Term) {
    this.lastSeenCounter = Math.max(this.lastSeenCounter, term.counter)
    if (!this.knownTerm || compareTerm(term, this.knownTerm) > 0) this.knownTerm = term
  }

  private nextTerm(): Term {
    const storage = this.env.storage
    try {
      if (!storage) throw new Error('no storage')
      const stored = Number.parseInt(storage.getItem(COUNTER_KEY) ?? '0', 10)
      const counter = Math.max(Number.isFinite(stored) ? stored : 0, this.lastSeenCounter) + 1
      storage.setItem(COUNTER_KEY, String(counter))
      return { counter, ownerId: this.id }
    } catch {
      // localStorage 無法使用時改用 Date.now()
      return { counter: Math.max(Date.now(), this.lastSeenCounter + 1), ownerId: this.id }
    }
  }

  private hasFreshOtherLeader() {
    return (
      this.lastHeartbeatAt !== null &&
      this.knownTerm !== null &&
      this.knownTerm.ownerId !== this.id &&
      Date.now() - this.lastHeartbeatAt < STALE_MS
    )
  }

  private scheduleClaim() {
    this.clearClaim()
    if (!this.enabled || this.suspended || !this.env.isVisible()) return
    const delay = CLAIM_DELAY_BASE_MS + (this.env.random ?? Math.random)() * CLAIM_DELAY_JITTER_MS
    this.claimTimer = setTimeout(() => {
      this.claimTimer = null
      if (!this.enabled || this.suspended || !this.env.isVisible()) return
      if (this.hasFreshOtherLeader()) this.becomeFollower()
      else this.becomeLeader()
    }, delay)
  }

  private becomeLeader() {
    const term = this.nextTerm()
    this.remember(term)
    this.term = term
    this.role = 'leader'
    this.clearStale()
    this.env.post({ type: 'leader-announcement', from: this.id, term })
    this.clearHeartbeat()
    this.env.post({ type: 'leader-heartbeat', from: this.id, term })
    this.heartbeatTimer = setInterval(() => {
      if (this.role === 'leader' && this.term)
        this.env.post({ type: 'leader-heartbeat', from: this.id, term: this.term })
    }, HEARTBEAT_MS)
    this.emit()
  }

  private becomeFollower() {
    const changed = this.role !== 'follower' || this.term !== this.knownTerm
    this.role = 'follower'
    this.term = this.knownTerm
    this.clearHeartbeat()
    this.resetStale()
    if (changed) this.emit()
  }

  private release(to?: string) {
    if (this.role === 'leader' && this.term) {
      this.env.post({ type: 'leader-release', from: this.id, term: this.term, ...(to === undefined ? {} : { to }) })
    }
    this.becomeFollower()
  }

  /** follower 超過 3 秒沒收到心跳：判定 leader 失效，可見的分頁爭取 leader */
  private resetStale() {
    this.clearStale()
    this.staleTimer = setTimeout(() => {
      this.staleTimer = null
      this.suspended = false
      this.term = null
      this.emit()
      if (this.env.isVisible()) this.scheduleClaim()
    }, STALE_MS)
  }

  private stop() {
    this.clearClaim()
    this.clearHeartbeat()
    this.clearStale()
    if (this.role === 'leader' && this.term) this.env.post({ type: 'leader-release', from: this.id, term: this.term })
    const changed = this.role !== 'follower' || this.term !== null
    this.role = 'follower'
    this.term = null
    this.knownTerm = null
    this.lastHeartbeatAt = null
    this.suspended = false
    if (changed) this.emit()
  }

  private clearClaim() {
    if (this.claimTimer) clearTimeout(this.claimTimer)
    this.claimTimer = null
  }

  private clearHeartbeat() {
    if (this.heartbeatTimer) clearInterval(this.heartbeatTimer)
    this.heartbeatTimer = null
  }

  private clearStale() {
    if (this.staleTimer) clearTimeout(this.staleTimer)
    this.staleTimer = null
  }
}
