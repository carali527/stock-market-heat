<script setup lang="ts">
import { computed } from 'vue'
import type { StockDetail } from '@/api/types'
import AsOfNote from '../AsOfNote.vue'
import { formatPct, formatPrice, formatRatio, trendClass } from '@/utils/format'

// SPEC §3.5 關鍵指標卡：量比、RSI14、和 MA20／MA60 的距離、本益比、殖利率、52 週區間條。
// ETF 只顯示價量相關的欄位。數字依快照的資料日期
const props = defineProps<{ stock: StockDetail }>()

const metrics = computed(() => {
  const s = props.stock
  const items: { label: string; value: string; tone?: string }[] = [
    { label: '量比（5 日）', value: formatRatio(s.volumeRatio5d), tone: (s.volumeRatio5d ?? 0) >= 2 ? 'text-up' : '' },
    { label: 'RSI 14', value: s.rsi14 == null ? '—' : s.rsi14.toFixed(1) },
    { label: '距 MA20', value: formatPct(s.ma20GapPct, 1), tone: trendClass(s.ma20GapPct) },
    { label: '距 MA60', value: formatPct(s.ma60GapPct, 1), tone: trendClass(s.ma60GapPct) },
  ]
  if (!s.isEtf) {
    items.push(
      { label: '本益比', value: s.pe == null ? '—' : s.pe.toFixed(1) },
      { label: '殖利率', value: s.dividendYield == null ? '—' : `${s.dividendYield.toFixed(2)}%` },
    )
  }
  return items
})

const position = computed(() => {
  const { low52w: low, high52w: high, close } = props.stock
  if (low == null || high == null || close == null || high <= low) return null
  return Math.min(Math.max(((close - low) / (high - low)) * 100, 0), 100)
})
</script>

<template>
  <section class="card p-5" aria-labelledby="metrics-title">
    <div class="flex items-baseline justify-between gap-3">
      <h2 id="metrics-title" class="text-lg font-bold">關鍵指標</h2>
      <AsOfNote :as-of="props.stock.asOf" />
    </div>
    <dl class="mt-3 grid grid-cols-2 gap-2 sm:grid-cols-3">
      <div v-for="m in metrics" :key="m.label" class="rounded-lg bg-neutral-50 px-3 py-2 dark:bg-neutral-800/60">
        <dt class="text-[11px] text-neutral-500">{{ m.label }}</dt>
        <dd class="text-base font-bold tabular-nums" :class="m.tone">{{ m.value }}</dd>
      </div>
    </dl>
    <div class="mt-4">
      <p class="text-xs text-neutral-500">52 週區間</p>
      <div
        class="relative mt-2 h-1.5 rounded-full bg-gradient-to-r from-down via-neutral-300 to-up"
        role="img"
        :aria-label="`52 週最低 ${formatPrice(props.stock.low52w)}，最高 ${formatPrice(props.stock.high52w)}，目前 ${formatPrice(props.stock.close)}`"
      >
        <span
          v-if="position != null"
          class="absolute top-1/2 h-4 w-0.5 -translate-x-1/2 -translate-y-1/2 rounded bg-neutral-900 dark:bg-white"
          :style="{ left: `${position}%` }"
        />
      </div>
      <p class="mt-1.5 flex justify-between text-xs font-semibold tabular-nums">
        <span>{{ formatPrice(props.stock.low52w) }}</span>
        <span>{{ formatPrice(props.stock.high52w) }}</span>
      </p>
    </div>
  </section>
</template>
