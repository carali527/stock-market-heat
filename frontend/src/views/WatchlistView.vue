<script setup lang="ts">
import { Info, Pencil, Plus, RotateCw, Star, Trash2, X } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef, watch } from 'vue'
import { errorMessage } from '@/api/client'
import { fetchScreenerFields, fetchWatchlist } from '@/api/screener'
import type { WatchlistBatch } from '@/api/types'
import AttentionScore from '@/components/AttentionScore.vue'
import StockSearch from '@/components/StockSearch.vue'
import { useWatchlistStore } from '@/stores/watchlist'
import { formatDate, formatPct, formatPrice, formatRatio, trendClass } from '@/utils/format'

// SPEC §3.4 自選股 `/watchlist`（noindex）：列出自選清單裡的股票，一次批次請求取得全部資料
const watchlist = useWatchlistStore()

const data = shallowRef<WatchlistBatch | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
const presetNames = ref(new Map<string, { name: string; tag: string }>())
let seq = 0

// 只有代碼組合改變時才重新請求（改備註、跨分頁同步同一份清單時不重抓）
const symbolsKey = computed(() =>
  watchlist.items
    .map((i) => i.symbol)
    .sort()
    .join(','),
)

async function load() {
  const symbols = watchlist.items.map((i) => i.symbol)
  const token = ++seq
  if (!symbols.length) {
    data.value = null
    return
  }
  loading.value = true
  error.value = null
  try {
    const res = await fetchWatchlist(symbols)
    if (token === seq) data.value = res
  } catch (err) {
    if (token === seq) error.value = errorMessage(err)
  } finally {
    if (token === seq) loading.value = false
  }
}
watch(symbolsKey, load, { immediate: true })

const bySymbol = computed(() => new Map((data.value?.items ?? []).map((r) => [r.symbol, r])))
const rows = computed(() => watchlist.items.map((item) => ({ item, stock: bySymbol.value.get(item.symbol) ?? null })))
const summary = computed(() => {
  const stocks = rows.value.map((r) => r.stock).filter((s) => s !== null)
  return {
    count: watchlist.items.length,
    up: stocks.filter((s) => (s.changePct ?? 0) > 0).length,
    triggered: stocks.filter((s) => s.matchedPresets.length > 0).length,
  }
})

// ---------- 加入股票、備註 ----------
const adding = ref(false)
function addStock(symbol: string) {
  watchlist.add(symbol)
  adding.value = false
}

const editing = ref<string | null>(null)
const noteDraft = ref('')
function editNote(symbol: string, current = '') {
  editing.value = symbol
  noteDraft.value = current
}
function saveNote() {
  if (editing.value) watchlist.setNote(editing.value, noteDraft.value)
  editing.value = null
}

// ---------- noindex（SPEC §9.2） ----------
let robots: HTMLMetaElement | null = null
onMounted(async () => {
  document.title = '我的自選股｜stock-market-heat'
  robots = document.createElement('meta')
  robots.name = 'robots'
  robots.content = 'noindex'
  document.head.appendChild(robots)
  try {
    const res = await fetchScreenerFields()
    presetNames.value = new Map(res.presets.map((p) => [p.id, { name: p.name, tag: p.tag }]))
  } catch {
    // 標籤只會改用代碼顯示
  }
})
onBeforeUnmount(() => robots?.remove())
</script>

<template>
  <main class="mx-auto w-full max-w-6xl space-y-5 px-4 py-8">
    <div class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="flex items-center gap-2 text-xs font-bold tracking-[0.18em] text-brand-600 dark:text-brand-100">
          <Star :size="14" />YOUR WATCHLIST
        </p>
        <h1 class="mt-2 text-3xl font-bold tracking-tight">我的自選股</h1>
        <p class="mt-1 text-sm text-neutral-500">追蹤你關心的股票，以及今天符合的策略。</p>
      </div>
      <button
        v-if="!adding"
        type="button"
        class="flex items-center gap-1.5 rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white hover:bg-brand-700"
        @click="adding = true"
      >
        <Plus :size="16" />加入股票
      </button>
      <div v-else class="flex w-full items-center gap-2 sm:w-auto">
        <StockSearch pick autofocus placeholder="輸入代碼或名稱加入自選" @pick="addStock" />
        <button type="button" aria-label="取消加入" class="rounded-lg p-2 text-neutral-500" @click="adding = false">
          <X :size="18" />
        </button>
      </div>
    </div>

    <section class="card flex flex-wrap items-center gap-x-8 gap-y-3 px-5 py-4" aria-label="自選摘要">
      <div>
        <p class="text-xs text-neutral-500">自選股</p>
        <p class="text-2xl font-bold tabular-nums">{{ summary.count }} <span class="text-sm font-normal">檔</span></p>
      </div>
      <div class="border-l border-neutral-200 pl-8 dark:border-neutral-800">
        <p class="text-xs text-neutral-500">今日上漲</p>
        <p class="text-2xl font-bold text-up tabular-nums">
          {{ summary.up }} <span class="text-sm font-normal text-neutral-900 dark:text-neutral-100">檔</span>
        </p>
      </div>
      <div class="border-l border-neutral-200 pl-8 dark:border-neutral-800">
        <p class="text-xs text-neutral-500">策略觸發</p>
        <p class="text-2xl font-bold tabular-nums">
          {{ summary.triggered }} <span class="text-sm font-normal">檔</span>
        </p>
      </div>
      <p class="ml-auto flex items-center gap-1.5 text-xs text-neutral-500">
        <Info :size="14" />自選清單儲存在這個瀏覽器，跨分頁會自動同步。
      </p>
    </section>

    <section class="card overflow-hidden" aria-labelledby="list-title">
      <div class="flex items-baseline justify-between px-5 pt-5">
        <h2 id="list-title" class="text-lg font-bold">自選清單</h2>
        <p v-if="data" class="text-xs text-neutral-500">資料截至 {{ formatDate(data.asOf) }} 收盤</p>
      </div>

      <div v-if="!watchlist.items.length" class="px-5 py-12 text-center">
        <Star :size="28" class="mx-auto text-neutral-300" />
        <p class="mt-3 font-semibold">還沒有自選股</p>
        <p class="mt-1 text-sm text-neutral-500">按「加入股票」，或在任何列表點 ☆ 加入。</p>
      </div>
      <div v-else-if="error" role="alert" class="px-5 py-10 text-center">
        <p class="font-semibold">{{ error }}</p>
        <button
          type="button"
          class="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
          @click="load"
        >
          <RotateCw :size="15" />重新載入
        </button>
      </div>
      <div v-else class="mt-3 overflow-x-auto" :class="{ 'opacity-60': loading }">
        <table class="w-full min-w-[920px] text-sm">
          <thead>
            <tr
              class="border-y border-neutral-200 bg-neutral-50 text-left text-xs text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900/60"
            >
              <th class="py-2.5 pr-3 pl-5 font-medium">股票</th>
              <th class="py-2.5 pr-3 text-right font-medium">收盤</th>
              <th class="py-2.5 pr-3 text-right font-medium">漲跌幅</th>
              <th class="py-2.5 pr-3 text-right font-medium">量比</th>
              <th class="py-2.5 pr-3 pl-2 font-medium">關注度</th>
              <th class="py-2.5 pr-3 font-medium">今天符合的策略</th>
              <th class="py-2.5 pr-3 font-medium">備註</th>
              <th class="relative w-12 py-2.5 pr-4 font-medium"><span class="sr-only">移除</span></th>
            </tr>
          </thead>
          <tbody>
            <tr
              v-for="{ item, stock } in rows"
              :key="item.symbol"
              class="border-b border-neutral-100 last:border-0 dark:border-neutral-800/60"
            >
              <td class="py-3 pr-3 pl-5 whitespace-nowrap">
                <RouterLink :to="`/stocks/${item.symbol}`" class="font-semibold hover:underline">
                  {{ stock?.name ?? item.symbol }}
                </RouterLink>
                <p class="text-xs text-neutral-500">
                  {{ item.symbol }}
                  <template v-if="stock"> · {{ stock.isEtf ? 'ETF' : (stock.industryName ?? '—') }}</template>
                </p>
              </td>
              <template v-if="stock">
                <td class="py-3 pr-3 text-right font-semibold tabular-nums">{{ formatPrice(stock.close) }}</td>
                <td class="py-3 pr-3 text-right font-medium tabular-nums" :class="trendClass(stock.changePct)">
                  {{ formatPct(stock.changePct) }}
                </td>
                <td class="py-3 pr-3 text-right tabular-nums">{{ formatRatio(stock.volumeRatio5d) }}</td>
                <td class="py-3 pr-3 pl-2 whitespace-nowrap">
                  <span v-if="stock.isEtf" class="text-xs text-neutral-400">不計分</span>
                  <AttentionScore v-else :score="stock.attention" />
                </td>
                <td class="py-3 pr-3">
                  <span v-if="!stock.matchedPresets.length" class="text-neutral-400">—</span>
                  <span v-else class="flex flex-wrap gap-1">
                    <span
                      v-for="id in stock.matchedPresets"
                      :key="id"
                      class="rounded-full bg-brand-50 px-2 py-0.5 text-xs font-medium text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
                      >{{ presetNames.get(id)?.name ?? id }}</span
                    >
                  </span>
                </td>
              </template>
              <td v-else colspan="5" class="py-3 pr-3 text-neutral-500">
                {{ loading ? '載入中…' : '查無這檔股票的資料（可能已下市或代碼有誤）' }}
              </td>
              <td class="max-w-56 py-3 pr-3">
                <form v-if="editing === item.symbol" class="flex gap-1" @submit.prevent="saveNote">
                  <input
                    v-model="noteDraft"
                    maxlength="100"
                    :aria-label="`${item.symbol} 的備註`"
                    class="min-w-0 flex-1 rounded-lg border border-neutral-200 bg-white px-2 py-1 text-sm dark:border-neutral-700 dark:bg-neutral-900"
                    @keydown.esc="editing = null"
                  />
                  <button type="submit" class="rounded-lg bg-brand-600 px-2 text-xs font-semibold text-white">
                    儲存
                  </button>
                </form>
                <button
                  v-else
                  type="button"
                  class="group flex max-w-full items-center gap-1 text-left text-neutral-600 dark:text-neutral-300"
                  :aria-label="`編輯 ${item.symbol} 的備註`"
                  @click="editNote(item.symbol, item.note)"
                >
                  <span class="truncate">{{ item.note || '加備註' }}</span>
                  <Pencil :size="13" class="shrink-0 text-neutral-400 group-hover:text-neutral-700" />
                </button>
              </td>
              <td class="py-3 pr-4">
                <button
                  type="button"
                  :aria-label="`從自選移除 ${stock?.name ?? item.symbol}`"
                  class="rounded-md p-1.5 text-neutral-400 hover:text-up"
                  @click="watchlist.remove(item.symbol)"
                >
                  <Trash2 :size="15" />
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  </main>
</template>
