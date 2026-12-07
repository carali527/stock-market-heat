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
})
