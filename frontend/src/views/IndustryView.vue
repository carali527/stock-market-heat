<script setup lang="ts">
import { ArrowLeft, Factory, RotateCw } from 'lucide-vue-next'
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '@/api/client'
import { fetchIndustry } from '@/api/market'
import type { IndustryDetail } from '@/api/types'
import StockTable from '@/components/StockTable.vue'
import { formatDate, formatPct, trendClass } from '@/utils/format'

// SPEC §9.2 `/industries/:code`：產業內全部個股（不含 ETF），依漲跌幅排序
const route = useRoute()
const data = shallowRef<IndustryDetail | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)

const code = computed(() => String(route.params.code))
const date = computed(() => (typeof route.query.date === 'string' ? route.query.date : null))
const backLink = computed(() => (date.value ? { path: '/', query: { date: date.value } } : '/'))

const stats = computed(() => {
  const d = data.value
  if (!d) return []
  const up = d.items.filter((i) => (i.changePct ?? 0) > 0).length
  return [
    { label: '平均漲跌幅', value: formatPct(d.industry.changePct), tone: trendClass(d.industry.changePct) },
    { label: '成交值占比', value: d.industry.valueShare == null ? '—' : `${d.industry.valueShare.toFixed(1)}%` },
    {
      label: '上漲家數',
      value: `${up} / ${d.items.length}`,
      hint: d.industry.upRatio == null ? '' : `${(d.industry.upRatio * 100).toFixed(0)}%`,
    },
  ]
})

async function load() {
  loading.value = true
  error.value = null
  try {
    data.value = await fetchIndustry(code.value, date.value)
    document.title = `${data.value.industry.name}產業個股｜stock-market-heat`
  } catch (err) {
    data.value = null
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

watch([code, date], load, { immediate: true })
</script>

<template>
  <main class="mx-auto w-full max-w-6xl space-y-5 px-4 py-6">
    <RouterLink :to="backLink" class="inline-flex items-center gap-1.5 text-sm text-neutral-500 hover:underline">
      <ArrowLeft :size="15" />返回市場熱度
    </RouterLink>

    <div v-if="error" role="alert" class="card px-4 py-10 text-center">
      <p class="font-semibold">{{ error }}</p>
      <button
        type="button"
        class="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
        @click="load"
      >
        <RotateCw :size="15" />重新載入
      </button>
    </div>

    <div v-else-if="loading && !data" class="space-y-5" aria-busy="true" aria-label="載入中">
      <div class="h-24 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
      <div class="h-80 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
    </div>

    <template v-else-if="data">
      <header class="flex flex-wrap items-end justify-between gap-4">
        <div>
          <p class="flex items-center gap-2 text-xs font-bold tracking-[0.18em] text-brand-600 dark:text-brand-100">
            <Factory :size="14" />INDUSTRY
          </p>
          <h1 class="mt-2 text-3xl font-bold tracking-tight">{{ data.industry.name }}</h1>
          <p class="mt-1 text-sm text-neutral-500">
            資料截至 {{ formatDate(data.asOf) }} 收盤 · 共 {{ data.items.length }} 檔（不含 ETF）
          </p>
        </div>
      </header>

      <section class="card grid grid-cols-3 divide-x divide-neutral-200 px-5 py-4 dark:divide-neutral-800">
        <div v-for="s in stats" :key="s.label" class="px-4 first:pl-0">
          <p class="text-xs text-neutral-500">{{ s.label }}</p>
          <p class="text-xl font-bold tabular-nums" :class="s.tone">
            {{ s.value }}<span v-if="s.hint" class="ml-1 text-sm font-normal text-neutral-500">{{ s.hint }}</span>
          </p>
        </div>
      </section>

      <section class="card overflow-hidden" aria-label="產業個股">
        <StockTable :rows="data.items" extra="value" empty-text="這個產業今天沒有交易資料" />
      </section>
    </template>
  </main>
</template>
