import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { RealtimeCoordinator, WANT_TTL_MS, type Listener, type RealtimeState, type SocketLike } from './coordinator'
import type { Candle, ServerMessage } from './socket'
import { Bus, MemoryStorage } from './testBus'

// SPEC §9.4「驗收與測試」：訂閱合併與轉發

class FakeSocket implements SocketLike {
  connected = true
  closed = false
  set = new Set<string>()
  history: string[] = []
  constructor(readonly push: (m: ServerMessage) => void) {}
  get subscribed() {
    return [...this.set]
  }
  subscribe(symbol: string) {
    if (!this.set.has(symbol)) this.history.push(`+${symbol}`)
    this.set.add(symbol)
  }
  unsubscribe(symbol: string) {
    if (this.set.has(symbol)) this.history.push(`-${symbol}`)
    this.set.delete(symbol)
  }
  close() {
    this.closed = true
  }
}

interface Tab {
  c: RealtimeCoordinator
  visible: boolean
  sockets: FakeSocket[]
}

let bus: Bus
let storage: MemoryStorage

function tab(visible = true, withChannel = true): Tab {
  const t: Tab = { visible, sockets: [], c: null as unknown as RealtimeCoordinator }
  t.c = new RealtimeCoordinator({
    channel: withChannel ? bus.channel() : null,
    isVisible: () => t.visible,
    storage,
    random: () => Math.random(),
    createSocket: (onMessage) => {
      const s = new FakeSocket(onMessage)
      t.sockets.push(s)
      queueMicrotask(() => onMessage({ type: 'status', state: 'authenticated' }))
      return s
    },
  })
  return t
}

function recorder() {
  const log = { states: [] as RealtimeState[], snapshots: [] as Candle[][], candles: [] as Candle[] }
  const listener: Listener = {
    state: (s) => log.states.push(s),
    snapshot: (c) => log.snapshots.push(c),
    candle: (c) => log.candles.push(c),
  }
  return { log, listener }
}

const candle = (time: string, close = 1): Candle => ({ time, open: 1, high: 1, low: 1, close, volume: 1000 })
const liveSocket = (...tabs: Tab[]) => tabs.flatMap((t) => t.sockets).filter((s) => !s.closed)

beforeEach(() => {
  vi.useFakeTimers()
  bus = new Bus()
  storage = new MemoryStorage()
})
afterEach(() => vi.useRealTimers())

async function settle(ms = 2000) {
  await vi.advanceTimersByTimeAsync(ms)
}

describe('RealtimeCoordinator', () => {
  it('3 tabs watching 3 symbols: one connection, the 2 most recent are live, the 3rd is limited', async () => {
    const a = tab(false)
    const b = tab(false)
    const c = tab(true)
    const ra = recorder()
    const rb = recorder()
    const rc = recorder()
    a.c.watch('1101', ra.listener)
    b.c.watch('2317', rb.listener)
    c.c.watch('2330', rc.listener)
    await settle()
    // 依序變成可見：1101 → 2317 → 2330（c 一直可見，最近活動）
    a.visible = true
    a.c.onVisibilityChange()
    await settle(1500)
    b.visible = true
    b.c.onVisibilityChange()
    await settle(1500)
    c.c.onVisibilityChange()
    await settle(3000)

    const sockets = liveSocket(a, b, c)
    expect(sockets).toHaveLength(1)
    expect(sockets[0]!.subscribed.sort()).toHaveLength(2)
    const states = { a: ra.log.states.at(-1), b: rb.log.states.at(-1), c: rc.log.states.at(-1) }
    expect(Object.values(states).filter((s) => s === 'live')).toHaveLength(2)
    expect(Object.values(states).filter((s) => s === 'limited')).toHaveLength(1)
  })

  it('unsubscribes a symbol when its follower stops sending want for 3 seconds', async () => {
    const leader = tab()
    const follower = tab(false)
    leader.c.watch('2330', recorder().listener)
    await settle()
    follower.visible = true
    follower.c.watch('2317', recorder().listener)
    await settle(1500) // follower 變成可見並送出 request-leader → 它成為 leader
    const owner = leader.c.isOwner ? leader : follower
    const other = owner === leader ? follower : leader
    const socket = liveSocket(owner)[0]!
    await settle(1500)
    expect(socket.subscribed.length).toBeGreaterThanOrEqual(1)

    other.visible = false // 隱藏的分頁不再送 want
    const otherSymbol = other === leader ? '2330' : '2317'
    await settle(WANT_TTL_MS + 1500)
    expect(socket.subscribed).not.toContain(otherSymbol)
    expect(socket.history).toContain(`-${otherSymbol}`)
  })

  it('relays candles to visible followers only; a hidden tab catches up with request-snapshot', async () => {
    const leader = tab()
    leader.c.watch('2330', recorder().listener)
    await settle()
    const follower = tab(false) // 隱藏的分頁開啟即時：不搶 leader
    const r = recorder()
    follower.c.watch('2330', r.listener)
    await settle()
    expect(leader.c.isOwner).toBe(true)
    expect(follower.c.isOwner).toBe(false)

    // 兩個視窗並排、都可見：leader 不變，由 leader 轉發
    follower.visible = true
    const socket = liveSocket(leader)[0]!
    socket.push({ type: 'snapshot', symbol: '2330', candles: [candle('2026-12-17T09:00')] })
    await settle(10)
    expect(r.log.snapshots.at(-1)).toEqual([candle('2026-12-17T09:00')])
    socket.push({ type: 'candle', symbol: '2330', candle: candle('2026-12-17T09:01', 2) })
    await settle(10)
    expect(r.log.candles).toEqual([candle('2026-12-17T09:01', 2)])

    follower.visible = false
    socket.push({ type: 'candle', symbol: '2330', candle: candle('2026-12-17T09:02', 3) })
    await settle(10)
    expect(r.log.candles).toHaveLength(1) // 隱藏時不更新畫面

    follower.visible = true
    follower.c.onVisibilityChange()
    await settle(10)
    expect(r.log.snapshots.at(-1)).toEqual([
      candle('2026-12-17T09:00'),
      candle('2026-12-17T09:01', 2),
      candle('2026-12-17T09:02', 3),
    ])
  })

  it('after handover the new leader resubscribes what the tabs need', async () => {
    const a = tab()
    const b = tab(false)
    a.c.watch('2330', recorder().listener)
    b.c.watch('2317', recorder().listener)
    await settle(2000)
    expect(a.c.isOwner).toBe(true)

    a.visible = false
    b.visible = true
    a.c.onVisibilityChange()
    b.c.onVisibilityChange()
    await settle(3000)

    expect(b.c.isOwner).toBe(true)
    expect(a.sockets.every((s) => s.closed)).toBe(true) // 舊 leader 關閉自己的連線
    expect(liveSocket(b)[0]!.subscribed).toContain('2317')
  })

  it('reports full when the server budget is exhausted', async () => {
    const a = tab()
    const r = recorder()
    a.c.watch('2330', r.listener)
    await settle()
    liveSocket(a)[0]!.push({ type: 'subscription_full', symbol: '2330', message: '即時訂閱已滿，已改用非即時資料' })
    await settle(1500)
    expect(r.log.states.at(-1)).toBe('full')
    expect(liveSocket(a)[0]!.subscribed).not.toContain('2330')
  })

  it('without BroadcastChannel each tab connects on its own with no 2-symbol limit', async () => {
    const a = tab(true, false)
    for (const s of ['1101', '2317', '2330']) a.c.watch(s, recorder().listener)
    await settle()
    expect(a.c.isOwner).toBe(true)
    expect(liveSocket(a)[0]!.subscribed.sort()).toEqual(['1101', '2317', '2330'])
  })

  it('stops the socket and timers when nothing is watched', async () => {
    const a = tab()
    const off = a.c.watch('2330', recorder().listener)
    await settle()
    off()
    await settle()
    expect(a.sockets.every((s) => s.closed)).toBe(true)
    a.c.dispose()
    await vi.runOnlyPendingTimersAsync()
    expect(vi.getTimerCount()).toBe(0)
  })

  it('pause releases the channel and socket; resume reconnects with the same subscriptions', async () => {
    const a = tab()
    const { log, listener } = recorder()
    a.c.watch('2330', listener)
    await settle()
    expect(liveSocket(a)[0]!.subscribed).toEqual(['2330'])

    a.c.pause()
    expect(liveSocket(a)).toEqual([])
    expect(a.c.isOwner).toBe(false)
    await settle()
    expect(vi.getTimerCount()).toBe(0)

    a.c.resume(() => bus.channel())
    await settle()
    expect(a.c.isOwner).toBe(true)
    expect(liveSocket(a)).toHaveLength(1)
    expect(liveSocket(a)[0]!.subscribed).toEqual(['2330'])
    expect(log.states.at(-1)).toBe('live')
  })

  it('without BroadcastChannel, pause and resume reconnect the tab on its own', async () => {
    const a = tab(true, false)
    a.c.watch('2330', recorder().listener)
    await settle()
    expect(liveSocket(a)[0]!.subscribed).toEqual(['2330'])

    a.c.pause()
    expect(liveSocket(a)).toEqual([])
    a.c.resume(() => null)
    await settle()
    expect(liveSocket(a)).toHaveLength(1)
    expect(liveSocket(a)[0]!.subscribed).toEqual(['2330'])
  })

  it('pause then dispose is safe, and resume does nothing after dispose', async () => {
    const a = tab()
    a.c.watch('2330', recorder().listener)
    await settle()
    a.c.pause()
    a.c.dispose()
    a.c.resume(() => bus.channel())
    await settle()
    expect(liveSocket(a)).toEqual([])
  })
})

describe('跨日', () => {
  it('drops the previous day candles from the leader cache when a new day starts', async () => {
    const leader = tab()
    leader.c.watch('2330', recorder().listener)
    await settle()
    const follower = tab(false)
    const r = recorder()
    follower.c.watch('2330', r.listener)
    await settle()
    const socket = liveSocket(leader)[0]!
    socket.push({ type: 'snapshot', symbol: '2330', candles: [candle('2026-12-16T13:30')] })
    socket.push({ type: 'candle', symbol: '2330', candle: candle('2026-12-17T09:00') })
    await settle(10)
    follower.visible = true
    follower.c.onVisibilityChange()
    await settle(10)
    expect(r.log.snapshots.at(-1)).toEqual([candle('2026-12-17T09:00')])
  })
})
