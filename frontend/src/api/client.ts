// fetch 包裝層（SPEC §9.3）：帶 request id、把錯誤轉成中文、支援 AbortSignal。

export class ApiError extends Error {
  constructor(
    message: string,
    readonly status: number,
    readonly code: string,
    readonly requestId?: string,
  ) {
    super(message)
    this.name = 'ApiError'
  }
}

const FALLBACK_MESSAGES: Record<number, string> = {
  404: '找不到資料',
  422: '請求內容不正確',
  429: '請求過於頻繁，請稍後再試',
  502: '資料來源暫時無法取得，請稍後再試',
  503: '資料尚未準備好，請稍後再試',
}

export const NETWORK_ERROR_MESSAGE = '無法連線到伺服器，請稍後再試'

function newRequestId(): string {
  return crypto.randomUUID().replaceAll('-', '')
}

interface RequestOptions {
  signal?: AbortSignal
  method?: 'GET' | 'POST'
  body?: unknown
}

async function apiRequest<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const requestId = newRequestId()
  const headers: Record<string, string> = { 'X-Request-ID': requestId, Accept: 'application/json' }
  if (options.body !== undefined) headers['Content-Type'] = 'application/json'
  let res: Response
  try {
    res = await fetch(path, {
      method: options.method ?? 'GET',
      headers,
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
      signal: options.signal,
    })
  } catch (err) {
    if (err instanceof DOMException && err.name === 'AbortError') throw err
    throw new ApiError(NETWORK_ERROR_MESSAGE, 0, 'NETWORK_ERROR', requestId)
  }

  if (!res.ok) {
    const body = await res.json().catch(() => null)
    const error = body?.error
    // 後端的 message 一律是中文；沒有統一格式時（例如 proxy 錯誤）改用預設訊息
    const message =
      typeof error?.message === 'string' ? error.message : (FALLBACK_MESSAGES[res.status] ?? '載入失敗，請稍後再試')
    throw new ApiError(message, res.status, error?.code ?? 'HTTP_ERROR', error?.requestId ?? requestId)
  }
  return (await res.json()) as T
}

export function apiGet<T>(path: string, options: { signal?: AbortSignal } = {}): Promise<T> {
  return apiRequest<T>(path, options)
}

export function apiPost<T>(path: string, body: unknown, options: { signal?: AbortSignal } = {}): Promise<T> {
  return apiRequest<T>(path, { ...options, method: 'POST', body })
}

export function errorMessage(err: unknown): string {
  return err instanceof ApiError ? err.message : '載入失敗，請稍後再試'
}

export function isAbort(err: unknown): boolean {
  return err instanceof DOMException && err.name === 'AbortError'
}
