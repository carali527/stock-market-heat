import { flushPromises } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { ref } from 'vue'
import { ApiError } from '@/api/client'
import { fetchCandles } from '@/api/stocks'
import type { CandleBar, Timeframe } from '@/api/types'
import { useCandles } from './useKline'

vi.mock('@/api/stocks', () => ({ fetchCandles: vi.fn() }))

const bar = (close: number) =>
  ({ time: '2026-12-07T09:00:00', open: close, high: close, low: close, close, volume: 1 }) as unknown as CandleBar
const respond = (...rows: CandleBar[]) => ({ candles: rows }) as unknown as Awaited<ReturnType<typeof fetchCandles>>
const rateLimited = () => new ApiError('K 線查詢太頻繁，請稍後再試', 429, 'RATE_LIMITED')

describe('useCandles 載入失敗時的資料', () => {
  beforeEach(() => {
    vi.mocked(fetchCandles).mockReset()
  })

  it('同一組參數重新載入失敗時，保留上一次成功的資料', async () => {
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(101)))
    const { candles, error, reload } = useCandles(ref('2330'), ref<Timeframe>('1'), {})
    await flushPromises()

    vi.mocked(fetchCandles).mockRejectedValueOnce(rateLimited())
    await reload()

    expect(error.value).toBe('K 線查詢太頻繁，請稍後再試')
    expect(candles.value).toHaveLength(1)
  })

  it('換了股票後載入失敗，不顯示上一檔的資料', async () => {
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(101)))
    const symbol = ref('2330')
    const { candles, error } = useCandles(symbol, ref<Timeframe>('1'), {})
    await flushPromises()

    vi.mocked(fetchCandles).mockRejectedValueOnce(new ApiError('查無此股票', 404, 'NOT_FOUND'))
    symbol.value = '2317'
    await flushPromises()

    expect(error.value).toBe('查無此股票')
    expect(candles.value).toEqual([])
  })

  it('失敗後重新載入成功，會清掉錯誤並換成新資料', async () => {
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(101)))
    const { candles, error, reload } = useCandles(ref('2330'), ref<Timeframe>('1'), {})
    await flushPromises()

    vi.mocked(fetchCandles).mockRejectedValueOnce(rateLimited())
    await reload()
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(102), bar(103)))
    await reload()

    expect(error.value).toBeNull()
    expect(candles.value).toHaveLength(2)
  })
})
