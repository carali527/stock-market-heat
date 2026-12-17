import { afterEach, describe, expect, it, vi } from 'vitest'
import { getCoordinator } from './index'

// SPEC §9.4：頁面進入 bfcache 再還原時，同一個即時行情實例要接回來（不能留著已關閉的頻道）

class FakeBroadcastChannel {
  static instances: FakeBroadcastChannel[] = []
  closed = false
  constructor(readonly name: string) {
    FakeBroadcastChannel.instances.push(this)
  }
  postMessage() {}
  addEventListener() {}
  removeEventListener() {}
  close() {
    this.closed = true
  }
}

function pageEvent(type: 'pagehide' | 'pageshow', persisted: boolean) {
  const event = new Event(type)
  Object.defineProperty(event, 'persisted', { value: persisted })
  window.dispatchEvent(event)
}

afterEach(() => vi.unstubAllGlobals())

describe('realtime page lifecycle', () => {
  it('pagehide(persisted) releases the channel and pageshow(persisted) opens a new one on the same instance', () => {
    vi.stubGlobal('BroadcastChannel', FakeBroadcastChannel)
    const c = getCoordinator()
    const before = FakeBroadcastChannel.instances.at(-1)!
    expect(before.closed).toBe(false)

    pageEvent('pagehide', true)
    expect(before.closed).toBe(true)

    pageEvent('pageshow', true)
    expect(getCoordinator()).toBe(c)
    const after = FakeBroadcastChannel.instances.at(-1)!
    expect(after).not.toBe(before)
    expect(after.closed).toBe(false)
  })

  it('pagehide 且非 persisted 時釋放頻道，之後的 pageshow 不會重新開啟', () => {
    vi.stubGlobal('BroadcastChannel', FakeBroadcastChannel)
    getCoordinator()
    const before = FakeBroadcastChannel.instances.at(-1)!
    const count = FakeBroadcastChannel.instances.length

    pageEvent('pagehide', false)
    expect(before.closed).toBe(true)

    pageEvent('pageshow', false)
    expect(FakeBroadcastChannel.instances.length).toBe(count)
  })
})
