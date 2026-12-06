// SPEC §9.3 useSseStream、§15.9：AI 串流是 POST，不能用 EventSource，
// 改用 fetch + ReadableStream 解析 text/event-stream。

import { ApiError, NETWORK_ERROR_MESSAGE } from '@/api/client'

export interface SseEvent {
  event: string
  data: unknown
}

/** 增量解析：每次餵一段文字，回傳已經完整的事件（事件以空行分隔，可能被切在任何位置） */
export class SseParser {
  private buffer = ''

  feed(chunk: string): SseEvent[] {
    this.buffer += chunk.replaceAll('\r\n', '\n')
    const events: SseEvent[] = []
    let index: number
    while ((index = this.buffer.indexOf('\n\n')) !== -1) {
      const block = this.buffer.slice(0, index)
      this.buffer = this.buffer.slice(index + 2)
      let event = 'message'
      const data: string[] = []
      for (const line of block.split('\n')) {
        if (line.startsWith(':')) continue // 註解（keep-alive）
        const colon = line.indexOf(':')
        const field = colon === -1 ? line : line.slice(0, colon)
        const value = colon === -1 ? '' : line.slice(colon + 1).replace(/^ /, '')
        if (field === 'event') event = value
        else if (field === 'data') data.push(value)
      }
      if (!data.length) continue
      const raw = data.join('\n')
      let parsed: unknown = raw
      try {
        parsed = JSON.parse(raw)
      } catch {
        // 不是 JSON 就保留字串
      }
      events.push({ event, data: parsed })
    }
    return events
  }
}

/**
 * POST 後逐一回呼事件。非 2xx（例如限流 429）在開始串流之前就回應，轉成中文的 ApiError。
 */
export async function postSse(
  url: string,
  body: unknown,
  onEvent: (e: SseEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const requestId = crypto.randomUUID().replaceAll('-', '')
  let res: Response
  try {
    res = await fetch(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', Accept: 'text/event-stream', 'X-Request-ID': requestId },
      body: JSON.stringify(body),
      signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(NETWORK_ERROR_MESSAGE, 0, 'NETWORK_ERROR', requestId)
  }
  if (!res.ok || !res.body) {
    const payload = await res.json().catch(() => null)
    const error = payload?.error
    throw new ApiError(
      typeof error?.message === 'string' ? error.message : 'AI 暫時無法回應，請稍後再試',
      res.status,
      error?.code ?? 'HTTP_ERROR',
      error?.requestId ?? requestId,
    )
  }
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader()
  const parser = new SseParser()
  for (;;) {
    const { value, done } = await reader.read()
    if (done) break
    for (const e of parser.feed(value)) onEvent(e)
  }
}
