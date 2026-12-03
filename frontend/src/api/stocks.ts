import { apiGet } from './client'
import type { AnnouncementDetail, CandlesResponse, NewsPage, StockDetail, Timeframe } from './types'

type Opts = { signal?: AbortSignal }
const enc = encodeURIComponent

export const fetchStock = (symbol: string, opts?: Opts) => apiGet<StockDetail>(`/api/stocks/${enc(symbol)}`, opts)

export const fetchStockNews = (symbol: string, page: number, pageSize = 20, opts?: Opts) =>
  apiGet<NewsPage>(`/api/stocks/${enc(symbol)}/news?page=${page}&pageSize=${pageSize}`, opts)

export const fetchAnnouncement = (symbol: string, id: string, opts?: Opts) =>
  apiGet<AnnouncementDetail>(`/api/stocks/${enc(symbol)}/announcements/${enc(id)}`, opts)

export function fetchCandles(
  symbol: string,
  tf: Timeframe,
  range: { from?: string; to?: string } = {},
  opts?: Opts,
): Promise<CandlesResponse> {
  const q = new URLSearchParams({ tf })
  if (range.from) q.set('from', range.from)
  if (range.to) q.set('to', range.to)
  return apiGet<CandlesResponse>(`/api/stocks/${enc(symbol)}/candles?${q}`, opts)
}
