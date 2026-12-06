<script setup lang="ts">
import {
  AreaSeries,
  ColorType,
  createChart,
  type IChartApi,
  type ISeriesApi,
  type UTCTimestamp,
} from 'lightweight-charts'
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import type { CandleBar } from '@/api/types'
import { useTheme } from '@/composables/useTheme'
import { CHART_COLORS, toChartTime } from '@/utils/chart'

// SPEC §3.5 即時分頁：當日 1 分 K 收盤價的折線
const props = defineProps<{ candles: CandleBar[] }>()
const el = ref<HTMLDivElement | null>(null)
const { isDark } = useTheme()

let chart: IChartApi | null = null
let series: ISeriesApi<'Area'> | null = null
let lastLength = 0

function themeOptions() {
  const grid = isDark.value ? '#262626' : '#f0f0f0'
  return {
    layout: {
      background: { type: ColorType.Solid, color: 'transparent' },
      textColor: isDark.value ? '#a3a3a3' : '#737373',
      fontSize: 11,
    },
    grid: { vertLines: { color: grid }, horzLines: { color: grid } },
    timeScale: { borderColor: grid, timeVisible: true, secondsVisible: false },
    rightPriceScale: { borderColor: grid },
  }
}

function render() {
  if (!series) return
  // 時間必須嚴格遞增：去重後排序
  const byTime = new Map(props.candles.map((c) => [toChartTime(c.time, true) as number, c.close]))
  const data = [...byTime.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([time, value]) => ({ time: time as UTCTimestamp, value }))
  const last = data.at(-1)
  // 只有最後一根更新時用 update，避免整條線重畫
  if (last && data.length === lastLength && lastLength > 0) series.update(last)
  else {
    series.setData(data)
    chart?.timeScale().fitContent()
  }
  lastLength = data.length
}

onMounted(() => {
  if (!el.value) return
  chart = createChart(el.value, { autoSize: true, localization: { locale: 'zh-TW' }, ...themeOptions() })
  series = chart.addSeries(AreaSeries, {
    lineColor: CHART_COLORS.line,
    topColor: 'rgba(18, 121, 95, 0.28)',
    bottomColor: 'rgba(18, 121, 95, 0.02)',
    lineWidth: 2,
  })
  render()
})

watch(() => props.candles, render)
watch(isDark, () => chart?.applyOptions(themeOptions()))
onBeforeUnmount(() => chart?.remove())
</script>

<template>
  <div ref="el" class="h-[360px] w-full" role="img" aria-label="即時走勢圖" />
</template>
