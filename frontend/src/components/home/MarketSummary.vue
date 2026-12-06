<script setup lang="ts">
import { ArrowDownRight, ArrowUpRight, Check, TriangleAlert } from 'lucide-vue-next'
import { computed } from 'vue'
import type { Overview } from '@/api/types'
import { MARKET_STATUS_LABELS, formatDate, formatPct, formatValueYi } from '@/utils/format'

// SPEC §3.2 市場概況：資料日期、市場狀態、漲跌家數比例條、總成交值和 5 日均值比較
const props = defineProps<{ overview: Overview }>()

const breadth = computed(() => {
  const { up, down, flat } = props.overview.breadth
  const total = up + down + flat || 1
  return [
    { key: 'up', label: '上漲', count: up, pct: (up / total) * 100, bar: 'bg-up', text: 'text-up' },
    { key: 'flat', label: '平盤', count: flat, pct: (flat / total) * 100, bar: 'bg-neutral-300', text: '' },
    { key: 'down', label: '下跌', count: down, pct: (down / total) * 100, bar: 'bg-down', text: 'text-down' },
  ]
})

const vs5d = computed(() => props.overview.totalValueVs5dPct)
const stale = computed(() => props.overview.degraded.staleSources.length > 0)
</script>

<template>
  <section class="card p-5">
    <div class="flex items-start justify-between gap-2">
      <div>
        <h2 class="text-lg font-bold">市場概況</h2>
        <!-- SPEC §3.2：市場概況要有資料日期與市場狀態（設計稿 v0.2 沒有，依 SPEC 補上） -->
        <p class="text-xs text-neutral-500">
          資料日期
          <span class="font-semibold text-neutral-700 tabular-nums dark:text-neutral-300">{{
            formatDate(props.overview.asOf)
          }}</span>
          · 現在{{ MARKET_STATUS_LABELS[props.overview.marketStatus] }}
        </p>
        <p class="text-xs text-neutral-500">上市櫃普通股，不含 ETF</p>
      </div>
      <span
        v-if="!stale"
        class="flex shrink-0 items-center gap-1 rounded-full bg-brand-50 px-2.5 whitespace-nowrap py-1 text-xs font-medium text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
      >
        <Check :size="13" />資料已更新
      </span>
      <span
        v-else
        :title="`未更新的來源：${props.overview.degraded.staleSources.join('、')}`"
        class="flex shrink-0 items-center gap-1 rounded-full bg-amber-50 px-2.5 whitespace-nowrap py-1 text-xs font-medium text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
      >
        <TriangleAlert :size="13" />部分資料未更新
      </span>
    </div>

    <div class="mt-5 grid grid-cols-3 divide-x divide-neutral-200 dark:divide-neutral-800">
      <div v-for="b in breadth" :key="b.key" class="px-3 first:pl-0 last:pr-0">
        <div class="flex items-baseline justify-between gap-2">
          <span class="text-xs text-neutral-500">{{ b.label }}</span>
          <span class="text-2xl font-bold tabular-nums sm:text-3xl" :class="b.text">{{
            b.count.toLocaleString()
          }}</span>
        </div>
        <p class="text-right text-xs text-neutral-500 tabular-nums">{{ b.pct.toFixed(1) }}%</p>
      </div>
    </div>
    <div
      class="mt-3 flex h-2 gap-0.5 overflow-hidden rounded-full"
      role="img"
      :aria-label="breadth.map((b) => `${b.label} ${b.count} 家`).join('，')"
    >
      <span v-for="b in breadth" :key="b.key" :class="b.bar" :style="{ width: `${b.pct}%` }" />
    </div>

    <div class="mt-5 grid grid-cols-2 divide-x divide-neutral-200 text-sm dark:divide-neutral-800">
      <div class="flex items-baseline justify-between pr-4">
        <span class="text-neutral-500">總成交值</span>
        <span class="text-lg font-bold tabular-nums">{{ formatValueYi(props.overview.totalValue) }}</span>
      </div>
      <div class="flex items-baseline justify-between pl-4">
        <span class="text-neutral-500">較 5 日均值</span>
        <span
          class="flex items-center gap-0.5 text-lg font-bold tabular-nums"
          :class="vs5d == null ? '' : vs5d >= 0 ? 'text-up' : 'text-down'"
        >
          <ArrowUpRight v-if="vs5d != null && vs5d >= 0" :size="18" />
          <ArrowDownRight v-else-if="vs5d != null" :size="18" />
          {{ vs5d == null ? '—' : formatPct(Math.abs(vs5d), 1) }}
        </span>
      </div>
    </div>
  </section>
</template>
