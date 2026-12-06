// 測試用：模擬同一個瀏覽器裡的多個分頁（BroadcastChannel 非同步送達、各自的可見狀態）。

import type { ChannelLike } from './coordinator'

export class Bus {
  private members = new Set<FakeChannel>()

  channel(): FakeChannel {
    const ch = new FakeChannel(this)
    this.members.add(ch)
    return ch
  }

  deliver(from: FakeChannel, message: unknown) {
    for (const ch of this.members) {
      if (ch !== from && !ch.closed) {
        // BroadcastChannel 是非同步送達，而且是結構化複製
        const copy = structuredClone(message)
        setTimeout(() => ch.dispatch(copy), 0)
      }
    }
  }
}

export class FakeChannel implements ChannelLike {
  closed = false
  sent: unknown[] = []
  private handlers = new Set<(event: MessageEvent) => void>()

  constructor(private bus: Bus) {}

  postMessage(message: unknown) {
    if (this.closed) return
    this.sent.push(message)
    this.bus.deliver(this, message)
  }

  addEventListener(_type: 'message', listener: (event: MessageEvent) => void) {
    this.handlers.add(listener)
  }

  removeEventListener(_type: 'message', listener: (event: MessageEvent) => void) {
    this.handlers.delete(listener)
  }

  close() {
    this.closed = true
  }

  dispatch(data: unknown) {
    if (this.closed) return
    for (const h of this.handlers) h({ data } as MessageEvent)
  }
}

export class MemoryStorage {
  private map = new Map<string, string>()
  getItem(key: string) {
    return this.map.get(key) ?? null
  }
  setItem(key: string, value: string) {
    this.map.set(key, value)
  }
}
