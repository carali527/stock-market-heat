import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import type { ScreenerQuery } from '@/api/types'
import { STRATEGIES_KEY, useStrategiesStore } from '@/stores/strategies'
import { useWatchlistStore } from '@/stores/watchlist'
import { formatCondition, formatMetric } from './format'
import { DEFAULT_QUERY, cloneQuery, decodeQuery, encodeQuery, sameConditions } from './screenerQuery'

const query: ScreenerQuery = {
  market: ['OTC'],
  industry: ['24', '28'],
  includeEtf: true,
  conditions: [
    { field: 'volume_ratio_5d', op: '>=', value: 2 },
    { field: 'cross_above_ma60', op: '==', value: true },
  ],
  sort: { field: 'change_pct', dir: 'asc' },
  limit: 200,
}

describe('screener URL serialization (SPEC §8.2)', () => {
  it('round-trips through base64url', () => {
    const q = encodeQuery(query)
    expect(q).toMatch(/^[A-Za-z0-9_-]+$/) // 網址安全，沒有 +/=
    expect(decodeQuery(q)).toEqual(query)
  })

  it('omits defaults to keep the URL short', () => {
    const short = encodeQuery({ ...DEFAULT_QUERY, conditions: [{ field: 'rsi14', op: '<=', value: 30 }] })
    expect(JSON.parse(atob(short.replaceAll('-', '+').replaceAll('_', '/')))).toEqual({ c: [['rsi14', '<=', 30]] })
    expect(decodeQuery(encodeQuery(DEFAULT_QUERY))).toEqual(DEFAULT_QUERY)
  })

  it('handles Chinese-free payloads and returns null for broken input', () => {
    expect(decodeQuery('not base64!!')).toBeNull()
    expect(decodeQuery('')).toBeNull()
    expect(decodeQuery(btoa('"string"'))).toBeNull()
  })

  it('compares conditions regardless of order', () => {
    expect(sameConditions(query.conditions, [...query.conditions].reverse())).toBe(true)
    expect(sameConditions(query.conditions, query.conditions.slice(1))).toBe(false)
    const copy = cloneQuery(query)
    copy.conditions[0]!.value = 3
    expect(query.conditions[0]!.value).toBe(2) // 深複製
  })
})

describe('formatters', () => {
  it('formats conditions and metrics with units', () => {
    expect(formatCondition({ op: '>=', value: 2 }, { label: '量比（5 日）', type: 'number', unit: '倍' })).toBe(
      '量比（5 日） ≥ 2 倍',
    )
    expect(formatCondition({ op: '>=', value: 3 }, { label: '漲跌幅', type: 'number', unit: '%' })).toBe('漲跌幅 ≥ 3%')
    expect(formatCondition({ op: '==', value: true }, { label: '52 週新高', type: 'boolean' })).toBe('52 週新高')
    expect(formatCondition({ op: '==', value: false }, { label: '52 週新高', type: 'boolean' })).toBe('52 週新高：否')
    expect(formatMetric(true, { type: 'boolean' })).toBe('是')
    expect(formatMetric(1523.4, { type: 'number', unit: '億元' })).toBe('1,523 億元')
    expect(formatMetric(null, { type: 'number' })).toBe('—')
  })
})

describe('strategies store (SPEC §3.3 我的策略)', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('saves named strategies to localStorage, overwriting the same name, and deletes', () => {
    const store = useStrategiesStore()
    store.add('  我的爆量  ', query)
    const second = store.add('我的爆量', DEFAULT_QUERY)
    expect(store.items).toHaveLength(1)
    expect(store.items[0]!.name).toBe('我的爆量')
    expect(JSON.parse(localStorage.getItem(STRATEGIES_KEY)!)[0].query).toEqual(DEFAULT_QUERY)
    store.remove(second.id)
    expect(store.items).toEqual([])
  })
})

describe('watchlist notes (SPEC §3.4)', () => {
  beforeEach(() => {
    localStorage.clear()
    setActivePinia(createPinia())
  })

  it('adds, edits and clears notes without duplicating symbols', () => {
    const store = useWatchlistStore()
    store.add('2330')
    store.add('2330')
    store.setNote('2330', '  長期觀察  ')
    expect(store.items).toEqual([{ symbol: '2330', addedAt: expect.any(String), note: '長期觀察' }])
    store.setNote('2330', '')
    expect(store.items[0]).not.toHaveProperty('note')
    store.remove('2330')
    expect(store.items).toEqual([])
  })
})
