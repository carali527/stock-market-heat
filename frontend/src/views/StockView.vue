<script setup lang="ts">
import { ArrowDownRight, ArrowLeft, ArrowUpRight, RotateCw, Sparkles, Star } from 'lucide-vue-next'
import { computed, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorMessage } from '@/api/client'
import { fetchStock } from '@/api/stocks'
import type { StockDetail } from '@/api/types'
import AsOfNote from '@/components/AsOfNote.vue'
import AiPanel from '@/components/stock/AiPanel.vue'
import AnnouncementsCard from '@/components/stock/AnnouncementsCard.vue'
import AttentionCard from '@/components/stock/AttentionCard.vue'
import KeyMetricsCard from '@/components/stock/KeyMetricsCard.vue'
import KlinePanel from '@/components/stock/KlinePanel.vue'
import NewsCard from '@/components/stock/NewsCard.vue'
import RealtimePanel from '@/components/stock/RealtimePanel.vue'
import { useWatchlistStore } from '@/stores/watchlist'
import { decodeQuery } from '@/utils/screenerQuery'
import { formatDate, formatLots, formatPct, formatPrice, formatValueYi, trendClass } from '@/utils/format'
import { headline, type Headline } from '@/utils/stockHeadline'

// SPEC §3.5 個股頁 `/stocks/:symbol?tab=overview|kline|realtime|ai`
const TABS = [
  { key: 'overview', label: '概覽' },
  { key: 'kline', label: 'K 線' },
  { key: 'realtime', label: '即時' },
  { key: 'ai', label: 'AI 解讀' },
] as const
type TabKey = (typeof TABS)[number]['key']

const route = useRoute()
const router = useRouter()
const watchlist = useWatchlistStore()

const symbol = computed(() => String(route.params.symbol).toUpperCase())
const tab = computed<TabKey>(() => {
  const t = route.query.tab
  return TABS.some((x) => x.key === t) ? (t as TabKey) : 'overview'
})

/** 從選股器進入時帶著篩選條件，AI 才會提供「為何符合篩選條件」範本 */
const screen = computed(() => decodeQuery(typeof route.query.q === 'string' ? route.query.q : null))

const stock = shallowRef<StockDetail | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)

// 頁首的收盤與漲跌（SPEC §3.5）：盤後採用當天收盤，否則沿用快照。模板只在 stock 有值時渲染，EMPTY 不會顯示
const EMPTY_HEADLINE: Headline = { date: '', close: null, change: null, changePct: null }
const head = computed(() => (stock.value ? headline(stock.value) : EMPTY_HEADLINE))

async function load() {
  loading.value = true
  error.value = null
  try {
    stock.value = await fetchStock(symbol.value)
    document.title = `${stock.value.name} ${stock.value.symbol} 股價、K 線與關注度｜stock-market-heat`
  } catch (err) {
    stock.value = null
    error.value = errorMessage(err)
    document.title = `${symbol.value}｜stock-market-heat`
  } finally {
    loading.value = false
  }
}
watch(symbol, load, { immediate: true })

function selectTab(key: TabKey) {
  router.replace({ query: { ...route.query, tab: key === 'overview' ? undefined : key } })
}

const watched = computed(() => stock.value != null && watchlist.has(stock.value.symbol))
const subtitle = computed(() => {
  const s = stock.value
  if (!s) return ''
  return `${s.isEtf ? 'ETF' : (s.industryName ?? '—')} · ${s.market === 'TSE' ? '上市' : '上櫃'}`
})
const basics = computed(() => {
  const s = stock.value
  if (!s) return []
  const rows = [
    { label: '開盤', value: formatPrice(s.open) },
    { label: '最高', value: formatPrice(s.high) },
    { label: '最低', value: formatPrice(s.low) },
    { label: '成交量', value: formatLots(s.volume) },
    { label: '成交值', value: formatValueYi(s.value) },
  ]
  if (!s.isEtf) {
    rows.push(
      { label: '淨值比', value: s.pb == null ? '—' : s.pb.toFixed(2) },
      {
        label: s.revenueMonth ? `月營收年增（${s.revenueMonth.replace('-', '/')}）` : '月營收年增',
        value: formatPct(s.revenueYoyPct, 1),
      },
    )
  }
  return rows
})
</script>

<template>
  <main class="mx-auto w-full max-w-6xl px-4 py-6">
    <RouterLink to="/" class="inline-flex items-center gap-1.5 text-sm text-neutral-500 hover:underline">
      <ArrowLeft :size="15" />返回市場熱度
    </RouterLink>

    <div v-if="error" role="alert" class="card mt-6 px-4 py-10 text-center">
      <p class="font-semibold">{{ error }}</p>
      <button
        type="button"
        class="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
        @click="load"
      >
        <RotateCw :size="15" />重新載入
      </button>
    </div>

    <div v-else-if="loading && !stock" class="mt-6 space-y-4" aria-busy="true" aria-label="載入中">
      <div class="h-20 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
      <div class="h-96 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
    </div>

    <template v-else-if="stock">
      <header class="mt-5 flex flex-wrap items-end justify-between gap-4">
        <div class="flex items-center gap-4">
          <span
            class="grid size-12 place-items-center rounded-xl bg-brand-600 text-xl font-bold text-white"
            aria-hidden="true"
            >{{ stock.name.slice(0, 1) }}</span
          >
          <div>
            <p class="text-xs text-neutral-500">{{ subtitle }}</p>
            <h1 class="text-3xl font-bold tracking-tight">
              {{ stock.name }} <span class="text-lg font-medium text-neutral-500">{{ stock.symbol }}</span>
            </h1>
          </div>
        </div>
        <div class="flex items-center gap-5">
          <div class="text-right">
            <p class="flex items-baseline justify-end gap-3">
              <span class="text-3xl font-bold tabular-nums">{{ formatPrice(head.close) }}</span>
              <span class="flex items-center gap-0.5 font-semibold tabular-nums" :class="trendClass(head.change)">
                <ArrowUpRight v-if="(head.change ?? 0) > 0" :size="18" />
                <ArrowDownRight v-else-if="(head.change ?? 0) < 0" :size="18" />
                {{ head.change == null ? '' : `${head.change > 0 ? '+' : ''}${head.change.toFixed(2)}` }}
                （{{ formatPct(head.changePct) }}）
              </span>
            </p>
            <p class="text-xs text-neutral-500">{{ formatDate(head.date) }} 收盤</p>
          </div>
          <button
            type="button"
            :aria-pressed="watched"
            class="flex items-center gap-1.5 rounded-xl border px-4 py-2 text-sm font-semibold"
            :class="
              watched
                ? 'border-amber-300 bg-amber-50 text-amber-700 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-300'
                : 'border-neutral-200 bg-white hover:bg-neutral-50 dark:border-neutral-700 dark:bg-neutral-900'
            "
            @click="watchlist.toggle(stock.symbol)"
          >
            <Star :size="16" :class="watched ? 'fill-amber-400 text-amber-400' : ''" />
            {{ watched ? '已加入自選' : '加入自選' }}
          </button>
        </div>
      </header>

      <nav
        role="tablist"
        aria-label="個股分頁"
        class="mt-5 flex gap-1 border-b border-neutral-200 dark:border-neutral-800"
      >
        <button
          v-for="t in TABS"
          :key="t.key"
          type="button"
          role="tab"
          :aria-selected="tab === t.key"
          class="-mb-px flex items-center gap-1.5 border-b-2 px-4 py-2.5 text-sm"
          :class="
            tab === t.key
              ? 'border-brand-600 font-semibold text-brand-700 dark:border-brand-100 dark:text-brand-100'
              : 'border-transparent text-neutral-500 hover:text-neutral-800 dark:hover:text-neutral-200'
          "
          @click="selectTab(t.key)"
        >
          <Sparkles v-if="t.key === 'ai'" :size="15" />{{ t.label }}
        </button>
      </nav>

      <div class="mt-5" role="tabpanel">
        <div
          v-if="tab === 'overview' || tab === 'kline'"
          class="grid grid-cols-[minmax(0,1fr)] gap-5 lg:grid-cols-[minmax(0,1fr)_22rem]"
        >
          <div class="min-w-0 space-y-5">
            <KlinePanel v-if="tab === 'kline'" :symbol="stock.symbol" />
            <template v-else>
              <section class="card p-5">
                <div class="flex items-baseline justify-between gap-3">
                  <h2 class="text-lg font-bold">行情</h2>
                  <AsOfNote :as-of="stock.asOf" />
                </div>
                <dl class="mt-3 grid grid-cols-2 gap-x-6 gap-y-3 sm:grid-cols-4">
                  <div v-for="b in basics" :key="b.label">
                    <dt class="text-xs text-neutral-500">{{ b.label }}</dt>
                    <dd class="font-semibold tabular-nums">{{ b.value }}</dd>
                  </div>
                </dl>
              </section>
              <div class="grid gap-5 xl:grid-cols-2">
                <NewsCard :key="stock.symbol" :initial="stock.news" />
                <AnnouncementsCard :items="stock.announcements" />
              </div>
            </template>
          </div>
          <aside class="space-y-5">
            <AttentionCard v-if="!stock.isEtf" :stock="stock" />
            <KeyMetricsCard :stock="stock" />
          </aside>
        </div>

        <RealtimePanel
          v-else-if="tab === 'realtime'"
          :symbol="stock.symbol"
          :as-of="stock.asOf"
          :snapshot-close="stock.close"
          :snapshot-change="stock.change"
        />

        <AiPanel
          v-else
          :key="stock.symbol"
          :symbol="stock.symbol"
          :name="stock.name"
          :as-of="stock.asOf"
          :screen="screen"
        />
      </div>
    </template>
  </main>
</template>
