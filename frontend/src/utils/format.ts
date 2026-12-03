// 顯示格式。漲跌顏色採台股慣例：紅漲綠跌（SPEC §4.3）。

const DASH = '—'

export function formatPrice(value: number | null | undefined): string {
  if (value == null) return DASH
  return value.toLocaleString('zh-TW', { minimumFractionDigits: 2, maximumFractionDigits: 2 })
}

export function formatSigned(value: number | null | undefined, digits = 2, suffix = ''): string {
  if (value == null) return DASH
  const fixed = Math.abs(value).toFixed(digits)
  if (Number(fixed) === 0) return `${(0).toFixed(digits)}${suffix}`
  return `${value > 0 ? '+' : '−'}${fixed}${suffix}`
}

export const formatPct = (value: number | null | undefined, digits = 2) => formatSigned(value, digits, '%')

/** 關注度：帶正負號、一位小數（SPEC §3.2） */
export const formatAttention = (value: number | null | undefined) => formatSigned(value, 1)

/** 成交值（元）→ 億 */
export function formatValueYi(value: number | null | undefined): string {
  if (value == null) return DASH
  // 不到 1 億改用「萬」，避免小型股顯示成「0 億」
  if (value < 1e8) return `${Math.round(value / 1e4).toLocaleString('zh-TW')} 萬`
  return `${(value / 1e8).toLocaleString('zh-TW', { maximumFractionDigits: value >= 1e10 ? 0 : 1 })} 億`
}

/** 成交量（股）→ 張 */
export function formatLots(volume: number | null | undefined): string {
  if (volume == null) return DASH
  return `${Math.round(volume / 1000).toLocaleString('zh-TW')} 張`
}

export function formatRatio(value: number | null | undefined, digits = 2): string {
  if (value == null) return DASH
  return `${value.toFixed(digits)} 倍`
}

/** 2026-11-30 → 2026/11/30 */
export const formatDate = (iso: string) => iso.replaceAll('-', '/')

export function formatTime(iso: string): string {
  return new Date(iso).toLocaleTimeString('zh-TW', {
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    timeZone: 'Asia/Taipei',
  })
}

/** 「2 小時前」；超過 7 天顯示日期 */
export function formatRelative(iso: string, now: Date = new Date()): string {
  const diff = (now.getTime() - new Date(iso).getTime()) / 1000
  if (diff < 60) return '剛剛'
  if (diff < 3600) return `${Math.floor(diff / 60)} 分鐘前`
  if (diff < 86400) return `${Math.floor(diff / 3600)} 小時前`
  if (diff < 86400 * 7) return `${Math.floor(diff / 86400)} 天前`
  return new Date(iso).toLocaleDateString('zh-TW', { timeZone: 'Asia/Taipei' })
}

export function trendClass(value: number | null | undefined): string {
  if (value == null || value === 0) return 'text-neutral-500 dark:text-neutral-400'
  return value > 0 ? 'text-up' : 'text-down'
}

/** §3.2 關注度分級文字 */
export function attentionLevel(score: number | null | undefined): string {
  if (score == null) return '資料不足'
  if (score >= 2) return '顯著高於近 20 日'
  if (score >= 1) return '高於近 20 日'
  if (score >= -1) return '和近 20 日相近'
  return '低於近 20 日'
}

export const ATTENTION_HELP = '新聞數、成交量、漲跌幅各自和該股近 20 日比較後的加權分數，0 代表和平常一樣。'

export const MARKET_STATUS_LABELS: Record<string, string> = {
  closed_holiday: '今日休市',
  pre_open: '盤前',
  open: '盤中交易',
  after_close: '市場已收盤',
}

/** 關注度三項組成：標籤與圖例色（設計稿 v0.2） */
export const ATTENTION_PARTS = [
  { key: 'news', label: '新聞', color: 'bg-part-news' },
  { key: 'volume', label: '量能', color: 'bg-part-volume' },
  { key: 'move', label: '漲跌', color: 'bg-part-move' },
] as const

/** 選股器欄位的值：布林顯示「是／否」，數字依單位格式化 */
export function formatMetric(
  value: number | boolean | null | undefined,
  field: { type: 'number' | 'boolean'; unit?: string },
): string {
  if (value == null) return DASH
  if (typeof value === 'boolean') return value ? '是' : '否'
  const digits = Math.abs(value) >= 1000 ? 0 : 2
  const text = value.toLocaleString('zh-TW', { maximumFractionDigits: digits })
  if (!field.unit) return text
  return field.unit === '%' ? `${text}%` : `${text} ${field.unit}`
}

/** 條件的文字：「量比（5 日） ≥ 2」「突破季線（MA60） 是」 */
export function formatCondition(
  c: { op: string; value: number | boolean },
  field: { label: string; type: 'number' | 'boolean'; unit?: string } | undefined,
): string {
  const label = field?.label ?? '未知欄位'
  if (typeof c.value === 'boolean') return `${label}${(c.op === '==') === c.value ? '' : '：否'}`
  const op = { '>=': '≥', '<=': '≤', '!=': '≠', '==': '=', '>': '>', '<': '<' }[c.op] ?? c.op
  const unit = field?.unit ? (field.unit === '%' ? '%' : ` ${field.unit}`) : ''
  return `${label} ${op} ${c.value}${unit}`
}
