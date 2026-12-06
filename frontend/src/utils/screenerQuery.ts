// SPEC §8.2 URL 序列化：把篩選條件壓成精簡格式，再用 base64url 編碼放進 `?q=`。
// 精簡格式：{ m: 市場, i: 產業, e: 包含 ETF(1/0), c: [[欄位, 運算子, 值]], s: [排序欄位, 方向] }

import type { Market, ScreenerCondition, ScreenerQuery } from '@/api/types'

export const RESULT_LIMIT = 200

export const DEFAULT_QUERY: ScreenerQuery = {
  market: ['TSE', 'OTC'],
  industry: [],
  includeEtf: false,
  conditions: [],
  sort: { field: 'attention', dir: 'desc' },
  limit: RESULT_LIMIT,
}

interface Compact {
  m?: Market[]
  i?: string[]
  e?: 0 | 1
  c?: [string, string, number | boolean][]
  s?: [string, 'asc' | 'desc']
}

function toBase64Url(text: string): string {
  const bytes = new TextEncoder().encode(text)
  let binary = ''
  for (const b of bytes) binary += String.fromCharCode(b)
  return btoa(binary).replaceAll('+', '-').replaceAll('/', '_').replace(/=+$/, '')
}

function fromBase64Url(value: string): string {
  const b64 = value.replaceAll('-', '+').replaceAll('_', '/')
  const binary = atob(b64 + '='.repeat((4 - (b64.length % 4)) % 4))
  return new TextDecoder().decode(Uint8Array.from(binary, (ch) => ch.charCodeAt(0)))
}

export function encodeQuery(q: ScreenerQuery): string {
  const compact: Compact = {}
  if (q.market.length !== 2) compact.m = q.market
  if (q.industry.length) compact.i = q.industry
  if (q.includeEtf) compact.e = 1
  if (q.conditions.length) compact.c = q.conditions.map((c) => [c.field, c.op, c.value])
  if (q.sort.field !== 'attention' || q.sort.dir !== 'desc') compact.s = [q.sort.field, q.sort.dir]
  return toBase64Url(JSON.stringify(compact))
}

/** 解不開時回傳 null（網址被改壞或來自舊版本） */
export function decodeQuery(value: string | null | undefined): ScreenerQuery | null {
  if (!value) return null
  try {
    const c = JSON.parse(fromBase64Url(value)) as Compact
    if (!c || typeof c !== 'object') return null
    const conditions: ScreenerCondition[] = (c.c ?? []).map(([field, op, v]) => ({ field, op, value: v }))
    return {
      market: Array.isArray(c.m) && c.m.length ? c.m : [...DEFAULT_QUERY.market],
      industry: Array.isArray(c.i) ? c.i : [],
      includeEtf: c.e === 1,
      conditions,
      sort: Array.isArray(c.s) ? { field: c.s[0], dir: c.s[1] === 'asc' ? 'asc' : 'desc' } : { ...DEFAULT_QUERY.sort },
      limit: RESULT_LIMIT,
    }
  } catch {
    return null
  }
}

export function cloneQuery(q: ScreenerQuery): ScreenerQuery {
  return {
    ...q,
    market: [...q.market],
    industry: [...q.industry],
    conditions: q.conditions.map((c) => ({ ...c })),
    sort: { ...q.sort },
  }
}

/** 套用預設策略時，比對目前條件是不是某個預設策略（用來標示目前套用中的策略） */
export function sameConditions(a: ScreenerCondition[], b: ScreenerCondition[]): boolean {
  const key = (list: ScreenerCondition[]) =>
    list
      .map((c) => `${c.field}${c.op}${c.value}`)
      .sort()
      .join('&')
  return key(a) === key(b)
}
