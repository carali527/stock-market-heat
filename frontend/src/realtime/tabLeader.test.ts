import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { Bus, MemoryStorage, type FakeChannel } from './testBus'
import { STALE_MS, TabLeader, isLeaderMessage } from './tabLeader'

// SPEC §9.4「驗收與測試」：leader 選舉

interface Tab {
  leader: TabLeader
  channel: FakeChannel
  visible: boolean
}

let bus: Bus
let storage: MemoryStorage

function tab(id: string, visible = true): Tab {
  const channel = bus.channel()
  const t: Tab = { channel, visible, leader: null as unknown as TabLeader }
  t.leader = new TabLeader(id, {
    post: (m) => channel.postMessage(m),
    isVisible: () => t.visible,
    storage,
    random: () => 0.5,
  })
  channel.addEventListener('message', (e) => {
    if (isLeaderMessage(e.data)) t.leader.handle(e.data)
  })
  return t
}

function leaders(...tabs: Tab[]) {
  return tabs.filter((t) => t.leader.isOwner).map((t) => t.leader.id)
}

beforeEach(() => {
  vi.useFakeTimers()
  bus = new Bus()
  storage = new MemoryStorage()
})
afterEach(() => vi.useRealTimers())

describe('TabLeader', () => {
  it('a single enabled tab becomes leader', async () => {
    const a = tab('a')
    a.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(450)
    expect(a.leader.isOwner).toBe(true)
    expect(a.leader.term?.counter).toBe(1)
  })

  it('moves leadership to a tab that becomes visible; the old leader releases', async () => {
    const a = tab('a')
    const b = tab('b', false)
    a.leader.setEnabled(true)
    b.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(1000)
    expect(leaders(a, b)).toEqual(['a'])

    a.visible = false
    b.visible = true
    b.leader.onVisibilityChange()
    await vi.advanceTimersByTimeAsync(1000)
    expect(leaders(a, b)).toEqual(['b'])
    expect(a.channel.sent.some((m) => (m as { type: string }).type === 'leader-release')).toBe(true)
    expect(b.leader.term!.counter).toBeGreaterThan(1)
  })

  it('a visible follower takes over 3 seconds after the leader stops heartbeating', async () => {
    const a = tab('a')
    const b = tab('b', false)
    a.leader.setEnabled(true)
    b.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(1000)
    expect(leaders(a, b)).toEqual(['a'])

    a.channel.close() // leader 分頁當掉：不再送心跳，也沒有 release
    b.visible = true
    await vi.advanceTimersByTimeAsync(STALE_MS - 500)
    expect(b.leader.isOwner).toBe(false)
    await vi.advanceTimersByTimeAsync(1000)
    expect(b.leader.isOwner).toBe(true)
  })

  it('ignores a delayed leader-release from an older term', async () => {
    const a = tab('a')
    const b = tab('b')
    a.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(1000)
    b.leader.setEnabled(true) // b 可見，request-leader 會讓 a 讓出
    await vi.advanceTimersByTimeAsync(1000)
    expect(leaders(a, b)).toEqual(['b'])

    a.leader.handle({ type: 'leader-heartbeat', from: 'b', term: b.leader.term! })
    b.leader.handle({ type: 'leader-release', from: 'a', term: { counter: 1, ownerId: 'a' } })
    await vi.advanceTimersByTimeAsync(1000)
    expect(leaders(a, b)).toEqual(['b'])
  })

  it('ends with exactly one leader when two tabs claim at the same time', async () => {
    const a = tab('a')
    const b = tab('b')
    a.leader.setEnabled(true)
    b.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(5000)
    expect(leaders(a, b)).toHaveLength(1)
  })

  it('a hidden tab does not claim leadership', async () => {
    const a = tab('a', false)
    a.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(5000)
    expect(a.leader.isOwner).toBe(false)
  })

  it('disabling releases leadership and clears every timer', async () => {
    const a = tab('a')
    a.leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(1000)
    a.leader.setEnabled(false)
    expect(a.leader.isOwner).toBe(false)
    expect(a.channel.sent.at(-1)).toMatchObject({ type: 'leader-release', from: 'a' })
    await vi.runOnlyPendingTimersAsync() // 送給其他分頁的訊息
    expect(vi.getTimerCount()).toBe(0)
  })

  it('falls back to Date.now() for the counter when storage is unavailable', async () => {
    const channel = bus.channel()
    const leader = new TabLeader('x', {
      post: (m) => channel.postMessage(m),
      isVisible: () => true,
      storage: null,
    })
    leader.setEnabled(true)
    await vi.advanceTimersByTimeAsync(500)
    expect(leader.term!.counter).toBeGreaterThan(1_000_000)
  })
})
