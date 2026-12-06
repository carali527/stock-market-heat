import { apiGet } from './client'
import type { IndustryDetail, MarketDates, Overview, StockListItem, YahooRanking, YahooRankType } from './types'

type Opts = { signal?: AbortSignal }

const withDate = (path: string, date?: string | null) => (date ? `${path}?date=${encodeURIComponent(date)}` : path)

export const fetchOverview = (date?: string | null, opts?: Opts) =>
  apiGet<Overview>(withDate('/api/market/overview', date), opts)

export const fetchDates = (opts?: Opts) => apiGet<MarketDates>('/api/market/dates', opts)

export const fetchStockList = (opts?: Opts) => apiGet<StockListItem[]>('/api/stocks', opts)

export const fetchIndustry = (code: string, date?: string | null, opts?: Opts) =>
  apiGet<IndustryDetail>(withDate(`/api/market/industries/${encodeURIComponent(code)}`, date), opts)

export const fetchYahoo = (type: YahooRankType, opts?: Opts) =>
  apiGet<YahooRanking>(`/api/rankings/yahoo?type=${type}`, opts)
