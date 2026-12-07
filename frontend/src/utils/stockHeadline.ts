import type { StockDetail } from '@/api/types'

/** 個股頁頁首的收盤與漲跌，以及它的日期（SPEC §3.5） */
export interface Headline {
  date: string
  close: number | null
  change: number | null
  changePct: number | null
}

/** 盤後有當天收盤就採用當天的日期與漲跌；否則沿用快照的收盤與快照的資料日期 */
export function headline(stock: Pick<StockDetail, 'asOf' | 'close' | 'change' | 'changePct' | 'quote'>): Headline {
  const q = stock.quote
  if (q) return { date: q.date, close: q.close, change: q.change, changePct: q.changePct }
  return { date: stock.asOf, close: stock.close, change: stock.change, changePct: stock.changePct }
}
