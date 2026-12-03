import { mount } from '@vue/test-utils'
import { afterEach, describe, expect, it, vi } from 'vitest'
import SafeMarkdown, { parseMarkdown } from '@/components/SafeMarkdown'
import { SseParser, postSse, type SseEvent } from './useSseStream'

describe('SseParser (SPEC §13：SSE 解析)', () => {
  it('parses events split at arbitrary chunk boundaries', () => {
    const raw =
      'event: meta\ndata: {"cached":false,"remainingToday":9}\n\nevent: delta\ndata: {"text":"你好"}\n\nevent: done\ndata: {}\n\n'
    const parser = new SseParser()
    const events: SseEvent[] = []
    for (let i = 0; i < raw.length; i += 7) events.push(...parser.feed(raw.slice(i, i + 7)))
    expect(events).toEqual([
      { event: 'meta', data: { cached: false, remainingToday: 9 } },
      { event: 'delta', data: { text: '你好' } },
      { event: 'done', data: {} },
    ])
  })

  it('handles CRLF, comments and multi-line data', () => {
    const parser = new SseParser()
    expect(parser.feed(': keep-alive\r\n\r\nevent: x\r\ndata: a\r\ndata: b\r\n\r\n')).toEqual([
      { event: 'x', data: 'a\nb' },
    ])
  })
})

describe('postSse', () => {
  afterEach(() => vi.unstubAllGlobals())

  function streamOf(text: string) {
    return new Response(
      new ReadableStream({
        start(controller) {
          controller.enqueue(new TextEncoder().encode(text))
          controller.close()
        },
      }),
      { headers: { 'Content-Type': 'text/event-stream' } },
    )
  }

  it('delivers events in order', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => streamOf('event: delta\ndata: {"text":"a"}\n\nevent: done\ndata: {}\n\n')),
    )
    const seen: string[] = []
    await postSse('/api/ai/stock', {}, (e) => seen.push(e.event))
    expect(seen).toEqual(['delta', 'done'])
  })

  it('turns a 429 before streaming into the Chinese message', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async () =>
        Response.json(
          { error: { code: 'RATE_LIMITED', message: '今日 AI 使用次數已達上限，請明天再試' } },
          { status: 429 },
        ),
      ),
    )
    await expect(postSse('/api/ai/stock', {}, () => {})).rejects.toMatchObject({
      message: '今日 AI 使用次數已達上限，請明天再試',
      status: 429,
    })
  })
})

describe('SafeMarkdown', () => {
  it('parses headings, lists, bold and paragraphs', () => {
    expect(parseMarkdown('### 標題\n\n- 一\n- 二\n\n1. 甲\n2. 乙\n\n段落\n接續')).toEqual([
      { type: 'heading', level: 3, text: '標題' },
      { type: 'list', ordered: false, items: ['一', '二'] },
      { type: 'list', ordered: true, items: ['甲', '乙'] },
      { type: 'paragraph', text: '段落 接續' },
    ])
  })

  it('never renders model output as HTML', () => {
    const wrapper = mount(SafeMarkdown, {
      props: { source: '**粗體** <img src=x onerror="alert(1)"> <script>alert(1)</script>' },
    })
    expect(wrapper.find('img').exists()).toBe(false)
    expect(wrapper.find('script').exists()).toBe(false)
    expect(wrapper.find('strong').text()).toBe('粗體')
    expect(wrapper.text()).toContain('<img src=x onerror="alert(1)">')
  })
})
