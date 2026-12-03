// AI 回答的 Markdown 呈現（SPEC §3.5）。模型輸出不能當 HTML 插入（XSS），
// 這裡只支援小標題、段落、條列、粗體，直接產生 VNode，不使用 v-html。

import { defineComponent, h, type PropType, type VNode } from 'vue'

export type Block =
  | { type: 'heading'; level: 1 | 2 | 3; text: string }
  | { type: 'list'; ordered: boolean; items: string[] }
  | { type: 'paragraph'; text: string }

export function parseMarkdown(source: string): Block[] {
  const blocks: Block[] = []
  let paragraph: string[] = []
  let list: { ordered: boolean; items: string[] } | null = null

  const flushParagraph = () => {
    if (paragraph.length) blocks.push({ type: 'paragraph', text: paragraph.join(' ') })
    paragraph = []
  }
  const flushList = () => {
    if (list) blocks.push({ type: 'list', ...list })
    list = null
  }

  for (const raw of source.replaceAll('\r\n', '\n').split('\n')) {
    const line = raw.trim()
    if (!line) {
      flushParagraph()
      flushList()
      continue
    }
    const heading = /^(#{1,6})\s+(.*)$/.exec(line)
    if (heading) {
      flushParagraph()
      flushList()
      blocks.push({ type: 'heading', level: Math.min(heading[1]!.length, 3) as 1 | 2 | 3, text: heading[2]! })
      continue
    }
    const bullet = /^[-*•]\s+(.*)$/.exec(line)
    const numbered = /^\d+[.)]\s+(.*)$/.exec(line)
    if (bullet || numbered) {
      flushParagraph()
      const ordered = Boolean(numbered)
      if (list && list.ordered !== ordered) flushList()
      list ??= { ordered, items: [] }
      list.items.push((bullet ?? numbered)![1]!)
      continue
    }
    flushList()
    paragraph.push(line)
  }
  flushParagraph()
  flushList()
  return blocks
}

/** 行內：只處理 **粗體**；其餘一律當純文字（Vue 會自動跳脫） */
export function renderInline(text: string): (string | VNode)[] {
  const out: (string | VNode)[] = []
  const pattern = /\*\*(.+?)\*\*/g
  let last = 0
  for (const m of text.matchAll(pattern)) {
    if (m.index > last) out.push(text.slice(last, m.index))
    out.push(h('strong', { class: 'font-semibold text-neutral-900 dark:text-neutral-100' }, m[1]))
    last = m.index + m[0].length
  }
  if (last < text.length) out.push(text.slice(last))
  return out
}

const HEADING_CLASS = {
  1: 'mt-4 text-lg font-bold first:mt-0',
  2: 'mt-4 text-base font-bold first:mt-0',
  3: 'mt-4 text-base font-semibold first:mt-0',
}

export default defineComponent({
  name: 'SafeMarkdown',
  props: { source: { type: String as PropType<string>, required: true } },
  setup(props) {
    return () =>
      h(
        'div',
        { class: 'space-y-2 text-sm leading-relaxed text-neutral-700 dark:text-neutral-300' },
        parseMarkdown(props.source).map((b) => {
          if (b.type === 'heading') return h(`h${b.level + 2}`, { class: HEADING_CLASS[b.level] }, renderInline(b.text))
          if (b.type === 'list')
            return h(
              b.ordered ? 'ol' : 'ul',
              { class: b.ordered ? 'list-decimal space-y-1 pl-5' : 'list-disc space-y-1 pl-5' },
              b.items.map((item) => h('li', renderInline(item))),
            )
          return h('p', renderInline(b.text))
        }),
      )
  },
})
