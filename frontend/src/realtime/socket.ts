// leader 分頁持有的 /ws/realtime 連線（SPEC §8.3、§9.3）。
// - 指數退避重連：500ms 逐步拉長到 30s
// - 35 秒沒收到任何訊息視為斷線（後端每 15 秒送 heartbeat）
// - 網路恢復（online 事件）時立即重連
// - 重連成功後重新送出所有訂閱

export interface Candle {
  time: string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
}

export type ServerMessage =
  | { type: 'status'; state: 'authenticated' | 'reconnecting' | 'error'; symbol?: string; message?: string }
  | { type: 'snapshot'; symbol: string; candles: Candle[] }
  | { type: 'candle'; symbol: string; candle: Candle }
  | { type: 'subscription_full'; symbol: string; message: string }
  | { type: 'heartbeat' }

export const BACKOFF_BASE_MS = 500
export const BACKOFF_CAP_MS = 30_000
export const SILENCE_TIMEOUT_MS = 35_000
const WATCHDOG_INTERVAL_MS = 5_000

export function realtimeUrl(): string {
  const { protocol, host } = window.location
  return `${protocol === 'https:' ? 'wss:' : 'ws:'}//${host}/ws/realtime`
}

export class RealtimeSocket {
  connected = false
  private ws: WebSocket | null = null
  private symbols = new Set<string>()
  private retry = 0
  private reconnectTimer: ReturnType<typeof setTimeout> | null = null
  private watchdog: ReturnType<typeof setInterval> | null = null
  private lastMessageAt = 0
  private closed = false
  private readonly onOnline = () => {
    if (!this.closed && !this.connected) this.connectNow()
  }

  constructor(
    private onMessage: (message: ServerMessage) => void,
    private onConnection: (connected: boolean) => void,
    private url: () => string = realtimeUrl,
    private createSocket: (url: string) => WebSocket = (url) => new WebSocket(url),
  ) {
    window.addEventListener('online', this.onOnline)
    this.connectNow()
  }

  subscribe(symbol: string) {
    if (this.symbols.has(symbol)) return
    this.symbols.add(symbol)
    this.send({ action: 'subscribe', symbol })
  }

  unsubscribe(symbol: string) {
    if (!this.symbols.delete(symbol)) return
    this.send({ action: 'unsubscribe', symbol })
  }

  get subscribed(): string[] {
    return [...this.symbols]
  }

  close() {
    this.closed = true
    window.removeEventListener('online', this.onOnline)
    this.clearTimers()
    this.teardown()
  }

  private send(payload: object) {
    if (this.ws?.readyState === WebSocket.OPEN) this.ws.send(JSON.stringify(payload))
  }

  private connectNow() {
    this.clearTimers()
    this.teardown()
    const ws = this.createSocket(this.url())
    this.ws = ws
    ws.onopen = () => {
      this.lastMessageAt = Date.now()
      this.setConnected(true)
      for (const symbol of this.symbols) ws.send(JSON.stringify({ action: 'subscribe', symbol }))
      this.watchdog = setInterval(() => {
        if (Date.now() - this.lastMessageAt > SILENCE_TIMEOUT_MS) this.scheduleReconnect()
      }, WATCHDOG_INTERVAL_MS)
    }
    ws.onmessage = (event) => {
      this.lastMessageAt = Date.now()
      this.retry = 0
      let message: ServerMessage
      try {
        message = JSON.parse(String(event.data))
      } catch {
        return
      }
      this.onMessage(message)
    }
    ws.onclose = () => this.scheduleReconnect()
    ws.onerror = () => this.scheduleReconnect()
  }

  private scheduleReconnect() {
    if (this.closed || this.reconnectTimer) return
    this.clearTimers()
    this.teardown()
    this.setConnected(false)
    const wait = Math.min(BACKOFF_CAP_MS, BACKOFF_BASE_MS * 2 ** this.retry) + Math.random() * 250
    this.retry += 1
    this.reconnectTimer = setTimeout(() => {
      this.reconnectTimer = null
      this.connectNow()
    }, wait)
  }

  private setConnected(value: boolean) {
    if (this.connected === value) return
    this.connected = value
    this.onConnection(value)
  }

  private teardown() {
    const ws = this.ws
    this.ws = null
    if (!ws) return
    ws.onopen = ws.onmessage = ws.onclose = ws.onerror = null
    try {
      ws.close()
    } catch {
      // 已經關閉
    }
  }

  private clearTimers() {
    if (this.reconnectTimer) clearTimeout(this.reconnectTimer)
    if (this.watchdog) clearInterval(this.watchdog)
    this.reconnectTimer = null
    this.watchdog = null
  }
}
