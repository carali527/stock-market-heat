import { describe, expect, it } from 'vitest'
import type { StockListItem } from '@/api/types'
import { searchStocks } from './search'

const item = (symbol: string, name: string, isEtf = false): StockListItem => ({
  symbol,
  name,
  market: 'TSE',
  industry: isEtf ? '00' : '24',
  industryName: isEtf ? 'ETF' : '半導體業',
  isEtf,
})

const LIST = [
  item('2330', '台積電'),
  item('23301', '其他'),
  item('0050', '元大台灣50', true),
  item('3711', '日月光投控'),
]

describe('searchStocks', () => {
  it('finds by name or code (SPEC §3.1)', () => {
    expect(searchStocks(LIST, '台積').map((i) => i.symbol)).toEqual(['2330'])
    expect(searchStocks(LIST, '2330')[0]?.symbol).toBe('2330')
  })

  it('ranks code prefix matches before name matches and shorter codes first', () => {
    expect(searchStocks(LIST, '23').map((i) => i.symbol)).toEqual(['2330', '23301'])
  })

  it('includes ETFs', () => {
    expect(searchStocks(LIST, '0050')[0]?.isEtf).toBe(true)
    expect(searchStocks(LIST, '台灣50')[0]?.symbol).toBe('0050')
  })

  it('returns nothing for blank query', () => {
    expect(searchStocks(LIST, '  ')).toEqual([])
  })
})
