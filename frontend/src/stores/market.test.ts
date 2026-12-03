import { createPinia, setActivePinia } from 'pinia'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { useMarketStore } from './market'

const overview = (asOf: string, isLatest: boolean) => ({ asOf, isLatest, marketStatus: 'after_close' })

beforeEach(() => setActivePinia(createPinia()))
afterEach(() => vi.unstubAllGlobals())

function stubFetch() {
  const fn = vi.fn(async (input: RequestInfo | URL) => {
    const url = String(input)
    const date = new URL(url, 'http://x').searchParams.get('date')
    return Response.json(date ? overview(date, false) : overview('2026-11-30', true))
  })
  vi.stubGlobal('fetch', fn)
  return fn
}

describe('market store', () => {
  it('shares one overview request between the market bar and the home page (SPEC §11.2)', async () => {
    const fetch = stubFetch()
    const store = useMarketStore()
    await Promise.all([store.ensureLatest(), store.loadOverview(null)])
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(store.latest?.asOf).toBe('2026-11-30')
    expect(store.overview?.asOf).toBe('2026-11-30')
  })

  it('reuses a recently loaded latest overview when the home page mounts later', async () => {
    const fetch = stubFetch()
    const store = useMarketStore()
    await store.ensureLatest()
    await store.loadOverview(null)
    await store.ensureLatest()
    expect(fetch).toHaveBeenCalledTimes(1)
    expect(store.overview?.asOf).toBe('2026-11-30')
  })

  it('keeps the latest overview for the market bar while viewing history', async () => {
    stubFetch()
    const store = useMarketStore()
    await store.loadOverview(null)
    await store.loadOverview('2026-10-30')
    expect(store.overview?.asOf).toBe('2026-10-30')
    expect(store.latest?.asOf).toBe('2026-11-30')
  })

  it('ignores a slower earlier response after switching dates', async () => {
    let release!: () => void
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: RequestInfo | URL) => {
        const date = new URL(String(input), 'http://x').searchParams.get('date')
        if (date === '2026-10-01') await new Promise<void>((r) => (release = r))
        return Response.json(overview(date ?? '2026-11-30', !date))
      }),
    )
    const store = useMarketStore()
    const slow = store.loadOverview('2026-10-01')
    await store.loadOverview('2026-10-30')
    release()
    await slow
    expect(store.overview?.asOf).toBe('2026-10-30')
    expect(store.loading).toBe(false)
  })

  it('exposes a Chinese error message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        Response.json({ error: { code: 'DATA_NOT_READY', message: '資料尚未準備好，請稍後再試' } }, { status: 503 }),
      ),
    )
    const store = useMarketStore()
    await store.loadOverview(null)
    expect(store.error).toBe('資料尚未準備好，請稍後再試')
  })
})
