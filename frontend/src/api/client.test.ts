import { afterEach, describe, expect, it, vi } from 'vitest'
import { ApiError, NETWORK_ERROR_MESSAGE, apiGet } from './client'

function mockFetch(impl: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response>) {
  const fn = vi.fn(impl)
  vi.stubGlobal('fetch', fn)
  return fn
}

afterEach(() => vi.unstubAllGlobals())

describe('apiGet', () => {
  it('sends a request id and parses JSON', async () => {
    const fetch = mockFetch(async () => Response.json({ ok: 1 }))
    await expect(apiGet('/api/x')).resolves.toEqual({ ok: 1 })
    const headers = fetch.mock.calls[0]![1]!.headers as Record<string, string>
    expect(headers['X-Request-ID']).toMatch(/^[0-9a-f]{32}$/)
  })

  it('uses the backend Chinese message from the unified error format', async () => {
    mockFetch(async () =>
      Response.json({ error: { code: 'NOT_FOUND', message: '查無該日資料', requestId: 'r1' } }, { status: 404 }),
    )
    const err = await apiGet('/api/x').catch((e) => e)
    expect(err).toBeInstanceOf(ApiError)
    expect(err).toMatchObject({ message: '查無該日資料', status: 404, code: 'NOT_FOUND', requestId: 'r1' })
  })

  it('falls back to a Chinese message when the body is not our format', async () => {
    mockFetch(async () => new Response('<html>Bad Gateway</html>', { status: 502 }))
    await expect(apiGet('/api/x')).rejects.toMatchObject({ message: '資料來源暫時無法取得，請稍後再試' })
  })

  it('maps network failures to a Chinese message', async () => {
    mockFetch(async () => {
      throw new TypeError('Failed to fetch')
    })
    await expect(apiGet('/api/x')).rejects.toMatchObject({ message: NETWORK_ERROR_MESSAGE, code: 'NETWORK_ERROR' })
  })

  it('rethrows aborts untouched', async () => {
    mockFetch(async () => {
      throw new DOMException('aborted', 'AbortError')
    })
    await expect(apiGet('/api/x')).rejects.toMatchObject({ name: 'AbortError' })
  })
})
