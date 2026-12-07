import { computed, ref, shallowRef, toValue, watch, type MaybeRefOrGetter } from 'vue'
import { errorMessage } from '@/api/client'
import { fetchCandles } from '@/api/stocks'
import type { CandleBar, Timeframe } from '@/api/types'
import { isIntraday } from '@/utils/chart'

// SPEC §9.3 useKlineRange：區間、解析度和預設值。預設日 K 約 6 個月、分 K 為當日（§3.5）

// K 線分頁列出的週期（SPEC §3.5）。1、15、30 分 K 的 API 仍保留，即時分頁的 REST 備援使用 1 分 K
export const TIMEFRAMES: { tf: Timeframe; label: string }[] = [
  { tf: 'D', label: '日K' },
  { tf: 'W', label: '週K' },
  { tf: 'M', label: '月K' },
  { tf: '5', label: '5分' },
  { tf: '60', label: '60分' },
]

export const RANGE_PRESETS = [
  { key: '1m', label: '近 1 個月', months: 1 },
  { key: '3m', label: '近 3 個月', months: 3 },
  { key: '6m', label: '近 6 個月', months: 6 },
  { key: '1y', label: '近 1 年', months: 12 },
  { key: '3y', label: '近 3 年', months: 36 },
] as const
export type RangePreset = (typeof RANGE_PRESETS)[number]['key']

const DEFAULT_PRESET: Record<'D' | 'W' | 'M', RangePreset> = { D: '6m', W: '3y', M: '3y' }

export function isoDate(d: Date): string {
  return d.toLocaleDateString('sv-SE', { timeZone: 'Asia/Taipei' }) // YYYY-MM-DD
}

export function presetRange(preset: RangePreset, today: string): { from: string; to: string } {
  const months = RANGE_PRESETS.find((p) => p.key === preset)!.months
  const [y, m, d] = today.split('-').map(Number) as [number, number, number]
  const start = new Date(Date.UTC(y, m - 1 - months, d))
  return { from: start.toISOString().slice(0, 10), to: today }
}

export function useKlineRange(today: MaybeRefOrGetter<string>) {
  const tf = ref<Timeframe>('D')
  const preset = ref<RangePreset>('6m')
  /** 分 K 的日期；空字串表示「當日」由後端決定 */
  const day = ref('')

  const range = computed<{ from?: string; to?: string }>(() => {
    if (isIntraday(tf.value)) return day.value ? { from: day.value, to: day.value } : {}
    return presetRange(preset.value, toValue(today))
  })

  function setTimeframe(next: Timeframe) {
    tf.value = next
    if (!isIntraday(next)) preset.value = DEFAULT_PRESET[next as 'D' | 'W' | 'M']
  }

  // 日、週、月 K 只能選預設區間（最長 3 年），不提供自訂日期；見 SPEC §3.5、ADR 0019
  return { tf, preset, day, range, setTimeframe }
}

/** SPEC §9.3 useCandles：呼叫 /api/stocks/:symbol/candles；區間超過 1 年由後端切段，前端只發一次請求 */
export function useCandles(
  symbol: MaybeRefOrGetter<string>,
  tf: MaybeRefOrGetter<Timeframe>,
  range: MaybeRefOrGetter<{ from?: string; to?: string }>,
) {
  const candles = shallowRef<CandleBar[]>([])
  const loading = ref(false)
  const error = ref<string | null>(null)
  // candles 是哪一組參數（股票、週期、區間）載入成功的；失敗時用來判斷舊資料還能不能留著
  let shownKey: string | null = null
  let seq = 0

  async function load() {
    const token = ++seq
    const key = JSON.stringify([toValue(symbol), toValue(tf), toValue(range)])
    loading.value = true
    error.value = null
    try {
      const res = await fetchCandles(toValue(symbol), toValue(tf), toValue(range))
      if (token === seq) {
        candles.value = res.candles
        shownKey = key
      }
    } catch (err) {
      if (token === seq) {
        error.value = errorMessage(err)
        // 換了股票、週期或區間後才失敗：舊的 K 棒是別的查詢，不能再顯示
        if (shownKey !== key) {
          candles.value = []
          shownKey = null
        }
      }
    } finally {
      if (token === seq) loading.value = false
    }
  }

  watch(
    () => [toValue(symbol), toValue(tf), JSON.stringify(toValue(range))],
    () => {
      if (toValue(symbol)) load()
    },
    { immediate: true },
  )

  return { candles, loading, error, reload: load }
}
