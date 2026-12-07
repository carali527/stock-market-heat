// API 回應型別（SPEC §8）

export type Market = 'TSE' | 'OTC'
export type MarketStatus = 'closed_holiday' | 'pre_open' | 'open' | 'after_close'

/** 關注度只依量價計算（ADR 0016），沒有新聞項 */
export interface AttentionParts {
  volume: number
  move: number
}

export interface StockRow {
  symbol: string
  name: string
  market: Market
  industry: string | null
  industryName: string | null
  isEtf: boolean
  close: number | null
  change: number | null
  changePct: number | null
  volume: number | null
  value: number | null
  volumeRatio5d: number | null
  attention: number | null
  attentionRank: number | null
  attentionParts: AttentionParts | null
}

export interface IndexQuote {
  code: 'TAIEX' | 'TPEX'
  name: string
  close: number | null
  change: number | null
  changePct: number | null
}

export interface IndustryHeat {
  code: string
  name: string
  changePct: number | null
  changePctValueWeighted: number | null
  valueShare: number | null
  valueVs5d: number | null
  upRatio: number | null
  topStocks: StockRow[]
}

export interface Announcement {
  id: string
  symbol: string
  name: string
  date: string
  time: string
  subject: string
  path: string
}

export interface AiSummary {
  status: 'ready' | 'pending' | 'failed'
  sections?: { title: string; text: string }[]
}

export type RankingKey = 'gainers' | 'losers' | 'value' | 'volumeSurge' | 'etf'

export interface Overview {
  asOf: string
  isLatest: boolean
  marketStatus: MarketStatus
  indices: IndexQuote[]
  breadth: { up: number; down: number; flat: number }
  totalValue: number
  totalValueVs5dPct: number | null
  industries: IndustryHeat[]
  attentionTop: StockRow[]
  rankings: Record<RankingKey, StockRow[]>
  announcements: { total: number; items: Announcement[] }
  aiSummary: AiSummary
  news: NewsItem[]
  degraded: { news: boolean; staleSources: string[] }
}

export interface MarketDates {
  latest: string
  dates: string[]
}

export interface StockListItem {
  symbol: string
  name: string
  market: Market
  industry: string | null
  industryName: string | null
  isEtf: boolean
}

export interface IndustryDetail {
  asOf: string
  industry: { code: string; name: string; changePct: number | null; valueShare: number | null; upRatio: number | null }
  items: StockRow[]
}

export type YahooRankType = 'volume' | 'change-up'

export interface YahooRanking {
  items: { symbol: string; name: string; price: number | null; changePct: number | null }[]
  sourceUrl: string
  fetchedAt: string
}

/** Yahoo股市 RSS 新聞：只有標題與原文連結，沒有股票代碼（ADR 0016） */
export interface NewsItem {
  newsId: string
  title: string
  url: string
  publishedAt: string
  source: string
}

/** 盤後的當天收盤（SPEC §3.5）：富果日 K 的當天那一根；盤前、盤中、休市或富果還沒併入時為 null */
export interface DayQuote {
  date: string
  close: number
  change: number | null
  changePct: number | null
}

export interface StockDetail extends StockRow {
  asOf: string
  quote: DayQuote | null
  matchedPresets: string[]
  open: number | null
  high: number | null
  low: number | null
  ma5: number | null
  ma20: number | null
  ma60: number | null
  ma20GapPct: number | null
  ma60GapPct: number | null
  rsi14: number | null
  high52w: number | null
  low52w: number | null
  pe: number | null
  dividendYield: number | null
  pb: number | null
  revenueYoyPct: number | null
  revenueMonth: string | null
  attentionLevel: string | null
  news: NewsItem[]
  announcements: Announcement[]
}

export interface AnnouncementDetail extends Announcement {
  description: string
  clause: string
  occurredDate: string | null
}

export type Timeframe = 'D' | 'W' | 'M' | '1' | '5' | '15' | '30' | '60'

export interface CandleBar {
  time: string
  open: number
  high: number
  low: number
  close: number
  volume: number | null
}

export interface CandlesResponse {
  symbol: string
  tf: Timeframe
  from: string
  to: string
  candles: CandleBar[]
}

export interface ScreenerField {
  field: string
  label: string
  type: 'number' | 'boolean'
  ops: string[]
  unit?: string
}

export interface ScreenerCondition {
  field: string
  op: string
  value: number | boolean
}

export interface ScreenerQuery {
  market: Market[]
  industry: string[]
  includeEtf: boolean
  conditions: ScreenerCondition[]
  sort: { field: string; dir: 'asc' | 'desc' }
  limit: number
}

export interface ScreenerPreset {
  id: string
  name: string
  tag: string
  description: string
  filter: ScreenerQuery
}

export interface ScreenerFields {
  fields: ScreenerField[]
  presets: ScreenerPreset[]
}

export type ScreenerRow = StockRow & {
  matchedPresets: string[]
  metrics: Record<string, number | boolean | null>
}

export interface ScreenerResult {
  asOf: string
  total: number
  items: ScreenerRow[]
}

export interface WatchlistBatch {
  asOf: string
  items: (StockRow & { matchedPresets: string[] })[]
  notFound: string[]
}

export interface AiQuota {
  remainingToday: number
  dailyLimit: number
  globalRemaining: number
  resetAt: string
}

export type AiTemplate = 'trend' | 'levels' | 'why_attention' | 'fundamentals' | 'explain_screen'
