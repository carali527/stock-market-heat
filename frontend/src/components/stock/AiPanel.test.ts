import { flushPromises, mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import type { SseEvent } from '@/composables/useSseStream'
import AiPanel from './AiPanel.vue'

const { postSse } = vi.hoisted(() => ({ postSse: vi.fn() }))
vi.mock('@/composables/useSseStream', () => ({ postSse }))
vi.mock('@/api/ai', () => ({
  fetchAiQuota: vi.fn(async () => ({
    remainingToday: 9,
    dailyLimit: 10,
    globalRemaining: 190,
    resetAt: '2026-12-08T00:00:00+08:00',
  })),
}))

function streamWith(events: SseEvent[]) {
  postSse.mockImplementation(async (_url: string, _body: unknown, onEvent: (e: SseEvent) => void) => {
    for (const e of events) onEvent(e)
  })
}

// 由測試自己決定每一次串流何時送事件、何時結束
interface PendingStream {
  onEvent: (e: SseEvent) => void
  signal: AbortSignal
  finish: (err?: unknown) => void
}

function controllableStreams() {
  const streams: PendingStream[] = []
  postSse.mockImplementation(
    (_url: string, _body: unknown, onEvent: (e: SseEvent) => void, signal: AbortSignal) =>
      new Promise<void>((resolve, reject) => {
        streams.push({ onEvent, signal, finish: (err) => (err === undefined ? resolve() : reject(err)) })
      }),
  )
  return streams
}

describe('AiPanel', () => {
  beforeEach(() => {
    postSse.mockReset()
  })

  it('shows the message from the unified error payload in an SSE error event', async () => {
    streamWith([
      { event: 'meta', data: { requestId: 'r1', cached: false, remainingToday: 9 } },
      {
        event: 'error',
        data: { error: { code: 'UPSTREAM_TIMEOUT', message: 'AI 回應逾時，請稍後再試', requestId: 'r1' } },
      },
    ])
    const wrapper = mount(AiPanel, { props: { symbol: '2330', name: '台積電', asOf: '2026-12-04', screen: null } })

    await wrapper
      .findAll('button')
      .find((b) => b.text().includes('近期走勢'))!
      .trigger('click')
    await flushPromises()

    expect(wrapper.find('[role="alert"]').text()).toContain('AI 回應逾時，請稍後再試')
  })

  it('a stopped stream cannot write into the next answer or end the next stream early', async () => {
    const streams = controllableStreams()
    const wrapper = mount(AiPanel, { props: { symbol: '2330', name: '台積電', asOf: '2026-12-04', screen: null } })
    const button = (label: string) => wrapper.findAll('button').find((b) => b.text().includes(label))!

    await button('近期走勢').trigger('click')
    await button('停止').trigger('click')
    await button('支撐與壓力').trigger('click')
    expect(streams).toHaveLength(2)
    expect(streams[0]!.signal.aborted).toBe(true)

    // 第一次串流被中止後，還送來殘留的內容，最後以中止的錯誤結束
    streams[0]!.onEvent({ event: 'delta', data: { text: '舊的內容' } })
    streams[0]!.finish(new DOMException('aborted', 'AbortError'))
    await flushPromises()

    expect(wrapper.text()).not.toContain('舊的內容')
    expect(button('支撐與壓力').attributes('disabled')).toBeDefined() // 第二次還在串流，範本按鈕仍停用
    expect(button('停止')).toBeDefined()

    streams[1]!.onEvent({ event: 'delta', data: { text: '新的內容' } })
    await flushPromises()
    expect(wrapper.text()).toContain('新的內容')

    streams[1]!.finish()
    await flushPromises()
    expect(button('支撐與壓力').attributes('disabled')).toBeUndefined()
  })
})
