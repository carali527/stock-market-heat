import { apiGet, apiPost } from './client'
import type { ScreenerFields, ScreenerQuery, ScreenerResult, WatchlistBatch } from './types'

let fieldsPromise: Promise<ScreenerFields> | null = null

/** 欄位與預設策略很少變動，整個頁面生命週期只抓一次 */
export function fetchScreenerFields(): Promise<ScreenerFields> {
  fieldsPromise ??= apiGet<ScreenerFields>('/api/screener/fields').catch((err) => {
    fieldsPromise = null
    throw err
  })
  return fieldsPromise
}

export const runScreener = (query: ScreenerQuery, opts: { signal?: AbortSignal } = {}) =>
  apiPost<ScreenerResult>('/api/screener', query, opts)

/** SPEC §3.4：自選股一次批次查詢（每次最多 50 檔） */
export const BATCH_SIZE = 50

export async function fetchWatchlist(symbols: string[]): Promise<WatchlistBatch> {
  const chunks: string[][] = []
  for (let i = 0; i < symbols.length; i += BATCH_SIZE) chunks.push(symbols.slice(i, i + BATCH_SIZE))
  const results = await Promise.all(
    chunks.map((c) => apiGet<WatchlistBatch>(`/api/stocks?symbols=${c.map(encodeURIComponent).join(',')}`)),
  )
  return {
    asOf: results[0]?.asOf ?? '',
    items: results.flatMap((r) => r.items),
    notFound: results.flatMap((r) => r.notFound),
  }
}
