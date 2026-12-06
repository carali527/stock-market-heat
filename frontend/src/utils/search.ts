import type { StockListItem } from '@/api/types'

/** 代碼開頭相符的排前面，其次是名稱包含；最多 limit 筆 */
export function searchStocks(list: StockListItem[], query: string, limit = 8): StockListItem[] {
  const q = query.trim().toUpperCase()
  if (!q) return []
  const byCode: StockListItem[] = []
  const byName: StockListItem[] = []
  for (const item of list) {
    if (item.symbol.startsWith(q)) byCode.push(item)
    else if (item.name.toUpperCase().includes(q)) byName.push(item)
  }
  byCode.sort((a, b) => a.symbol.length - b.symbol.length || a.symbol.localeCompare(b.symbol))
  return [...byCode, ...byName].slice(0, limit)
}
