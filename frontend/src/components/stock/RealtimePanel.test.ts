import { flushPromises, mount } from '@vue/test-utils'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { ApiError } from '@/api/client'
import { fetchCandles } from '@/api/stocks'
import type { CandleBar } from '@/api/types'
import RealtimePanel from './RealtimePanel.vue'

vi.mock('@/api/stocks', () => ({ fetchCandles: vi.fn() }))
// 盤中但沒有即時資料：只走 REST 分 K 備援（SPEC §3.5）
vi.mock('@/realtime', async () => {
  const { ref, shallowRef } = await import('vue')
  return {
    useRealtime: () => ({
      state: ref('offline'),
      candles: shallowRef([]),
      isOwner: ref(false),
      hasOtherOwner: ref(false),
    }),
  }
})
vi.mock('@/stores/market', () => ({
  useMarketStore: () => ({ latest: { marketStatus: 'open' }, ensureLatest: vi.fn() }),
}))
vi.mock('./LineChart.vue', async () => {
  const { defineComponent, h } = await import('vue')
  return {
    default: defineComponent({
      props: { candles: { type: Array, default: () => [] } },
      render: () => h('div', { 'data-testid': 'line-chart' }),
    }),
  }
})

const bar = (close: number) =>
  ({ time: '2026-12-07T09:00:00', open: close, high: close, low: close, close, volume: 1 }) as unknown as CandleBar
const respond = (...rows: CandleBar[]) => ({ candles: rows }) as unknown as Awaited<ReturnType<typeof fetchCandles>>
const rateLimited = () => new ApiError('K 線查詢太頻繁，請稍後再試', 429, 'RATE_LIMITED')
const props = { symbol: '2330', asOf: '2026-12-04', snapshotClose: 100, snapshotChange: 1 }

describe('RealtimePanel 非即時備援', () => {
  beforeEach(() => {
    // 只假造 setInterval，讓 30 秒輪詢可以手動推進；flushPromises 不受影響
    vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] })
    vi.mocked(fetchCandles).mockReset()
  })

  afterEach(() => {
    vi.useRealTimers()
  })

  it('輪詢失敗時保留上一次的圖，並標示更新失敗', async () => {
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(101)))
    const wrapper = mount(RealtimePanel, { props })
    await flushPromises()
    expect(wrapper.find('[data-testid="line-chart"]').exists()).toBe(true)

    vi.mocked(fetchCandles).mockRejectedValueOnce(rateLimited())
    await vi.advanceTimersByTimeAsync(30_000)
    await flushPromises()

    expect(wrapper.find('[data-testid="line-chart"]').exists()).toBe(true)
    expect(wrapper.text()).toContain('更新失敗：K 線查詢太頻繁，請稍後再試')
    expect(wrapper.find('[role="alert"]').exists()).toBe(false)
    wrapper.unmount()
  })

  it('下一次更新成功後，更新失敗的提示會消失', async () => {
    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(101)))
    const wrapper = mount(RealtimePanel, { props })
    await flushPromises()

    vi.mocked(fetchCandles).mockRejectedValueOnce(rateLimited())
    await vi.advanceTimersByTimeAsync(30_000)
    await flushPromises()
    expect(wrapper.text()).toContain('更新失敗')

    vi.mocked(fetchCandles).mockResolvedValueOnce(respond(bar(102)))
    await vi.advanceTimersByTimeAsync(30_000)
    await flushPromises()

    expect(wrapper.text()).not.toContain('更新失敗')
    expect(wrapper.find('[data-testid="line-chart"]').exists()).toBe(true)
    wrapper.unmount()
  })

  it('第一次載入就失敗時沒有圖，改顯示錯誤', async () => {
    vi.mocked(fetchCandles).mockRejectedValueOnce(
      new ApiError('資料來源暫時無法取得，請稍後再試', 502, 'UPSTREAM_ERROR'),
    )
    const wrapper = mount(RealtimePanel, { props })
    await flushPromises()

    expect(wrapper.find('[role="alert"]').text()).toContain('資料來源暫時無法取得，請稍後再試')
    expect(wrapper.find('[data-testid="line-chart"]').exists()).toBe(false)
    wrapper.unmount()
  })
})
