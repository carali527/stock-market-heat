<script setup lang="ts">
import {
  CandlestickSeries,
  ColorType,
  CrosshairMode,
  HistogramSeries,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type MouseEventParams,
  type Time,
} from 'lightweight-charts'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import type { CandleBar } from '@/api/types'
import { useTheme } from '@/composables/useTheme'
import { CHART_COLORS, formatBarTime, toChartTime } from '@/utils/chart'
import { formatLots, formatPrice, trendClass } from '@/utils/format'

// SPEC §3.5：蠟燭圖加成交量副圖；圖上方顯示游標所在 K 棒的開高低收量（量以張顯示）
const props = defineProps<{ candles: CandleBar[]; intraday: boolean }>()

const el = ref<HTMLDivElement | null>(null)
const hovered = shallowRef<CandleBar | null>(null)
const shown = computed(() => hovered.value ?? props.candles.at(-1) ?? null)
const { isDark } = useTheme()

let chart: IChartApi | null = null
let candleSeries: ISeriesApi<'Candlestick'> | null = null
let volumeSeries: ISeriesApi<'Histogram'> | null = null
let byTime = new Map<string, CandleBar>()

function themeOptions() {
  const text = isDark.value ? '#a3a3a3' : '#737373'
  const grid = isDark.value ? '#262626' : '#f0f0f0'
  return {
    layout: { background: { type: ColorType.Solid, color: 'transparent' }, textColor: text, fontSize: 11 },
    grid: { vertLines: { color: grid }, horzLines: { color: grid } },
    rightPriceScale: { borderColor: grid },
    timeScale: { borderColor: grid, timeVisible: props.intraday, secondsVisible: false },
  }
}

function render() {
  if (!candleSeries || !volumeSeries || !chart) return
  // lightweight-charts 要求時間嚴格遞增：依圖上的時間去重（同一時間保留最後一根）後排序
  byTime = new Map()
  const points = new Map<Time, CandleBar>()
  for (const c of props.candles) points.set(toChartTime(c.time, props.intraday), c)
  const sorted = [...points.entries()].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0))
  const bars = []
  const volumes = []
  for (const [time, c] of sorted) {
    byTime.set(String(time), c)
    bars.push({ time, open: c.open, high: c.high, low: c.low, close: c.close })
    volumes.push({
      time,
      value: (c.volume ?? 0) / 1000,
      color: c.close >= c.open ? CHART_COLORS.upVolume : CHART_COLORS.downVolume,
    })
  }
  candleSeries.setData(bars)
  volumeSeries.setData(volumes)
  chart.applyOptions(themeOptions())
  chart.timeScale().fitContent()
}

function onCrosshair(param: MouseEventParams) {
  hovered.value = param.time === undefined ? null : (byTime.get(String(param.time)) ?? null)
}

onMounted(() => {
  if (!el.value) return
  chart = createChart(el.value, {
    autoSize: true,
    crosshair: { mode: CrosshairMode.Normal },
    localization: { locale: 'zh-TW' },
    ...themeOptions(),
  })
  candleSeries = chart.addSeries(CandlestickSeries, {
    upColor: CHART_COLORS.up,
    downColor: CHART_COLORS.down,
    borderUpColor: CHART_COLORS.up,
    borderDownColor: CHART_COLORS.down,
    wickUpColor: CHART_COLORS.up,
    wickDownColor: CHART_COLORS.down,
  })
  // 成交量放在第二個 pane（副圖）
  volumeSeries = chart.addSeries(HistogramSeries, { priceFormat: { type: 'volume' } }, 1)
  chart.panes()[1]?.setHeight(90)
  chart.subscribeCrosshairMove(onCrosshair)
  render()
})

watch(() => [props.candles, props.intraday], render)
watch(isDark, () => chart?.applyOptions(themeOptions()))

onBeforeUnmount(() => {
  chart?.unsubscribeCrosshairMove(onCrosshair)
  chart?.remove()
  chart = null
})
</script>

<template>
  <div>
    <p class="flex min-h-5 flex-wrap gap-x-4 text-xs text-neutral-500 tabular-nums" aria-live="off">
      <template v-if="shown">
        <span>{{ formatBarTime(shown.time, props.intraday) }}</span>
        <span
          >開 <b class="text-neutral-900 dark:text-neutral-100">{{ formatPrice(shown.open) }}</b></span
        >
        <span
          >高 <b class="text-neutral-900 dark:text-neutral-100">{{ formatPrice(shown.high) }}</b></span
        >
        <span
          >低 <b class="text-neutral-900 dark:text-neutral-100">{{ formatPrice(shown.low) }}</b></span
        >
        <span
          >收 <b :class="trendClass(shown.close - shown.open)">{{ formatPrice(shown.close) }}</b></span
        >
        <span
          >量 <b class="text-neutral-900 dark:text-neutral-100">{{ formatLots(shown.volume) }}</b></span
        >
      </template>
    </p>
    <div ref="el" class="mt-2 h-[420px] w-full" role="img" aria-label="K 線圖與成交量" />
  </div>
</template>
