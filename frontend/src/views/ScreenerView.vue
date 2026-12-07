<script setup lang="ts">
import { Bookmark, Check, Columns3, Copy, Filter, RotateCw, Trash2, Zap } from 'lucide-vue-next'
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { errorMessage } from '@/api/client'
import { fetchScreenerFields, runScreener } from '@/api/screener'
import type { ScreenerField, ScreenerPreset, ScreenerQuery, ScreenerResult } from '@/api/types'
import ConditionEditor from '@/components/screener/ConditionEditor.vue'
import TextToFilter from '@/components/screener/TextToFilter.vue'
import AsOfNote from '@/components/AsOfNote.vue'
import StockTable from '@/components/StockTable.vue'
import { useMarketStore } from '@/stores/market'
import { useStrategiesStore } from '@/stores/strategies'
import { formatCondition } from '@/utils/format'
import { DEFAULT_QUERY, cloneQuery, decodeQuery, encodeQuery, sameConditions } from '@/utils/screenerQuery'

// SPEC §3.3 選股器 `/screener?q=`
const DEFAULT_PRESET = 'volume_surge_red' // 網址沒有條件時預設套用「爆量長紅」

const route = useRoute()
const router = useRouter()
const market = useMarketStore()
const strategies = useStrategiesStore()

const fields = shallowRef<ScreenerField[]>([])
const presets = shallowRef<ScreenerPreset[]>([])
const setupError = ref<string | null>(null)
const byField = computed(() => new Map(fields.value.map((f) => [f.field, f])))

const applied = computed<ScreenerQuery | null>(() => decodeQuery(route.query.q as string | undefined))
const draft = ref<ScreenerQuery>(cloneQuery(DEFAULT_QUERY))
const result = shallowRef<ScreenerResult | null>(null)
const loading = ref(false)
const error = ref<string | null>(null)
let seq = 0

const industries = computed(() => {
  const map = new Map<string, string>()
  for (const s of market.stocks) if (!s.isEtf && s.industry && s.industryName) map.set(s.industry, s.industryName)
  return [...map.entries()].map(([code, name]) => ({ code, name })).sort((a, b) => a.code.localeCompare(b.code))
})
const commonCount = computed(() => market.stocks.filter((s) => !s.isEtf).length)

function go(query: ScreenerQuery) {
  router.push({ query: { q: encodeQuery(query) } })
}

async function search(query: ScreenerQuery) {
  const token = ++seq
  loading.value = true
  error.value = null
  try {
    const res = await runScreener(query)
    if (token === seq) result.value = res
  } catch (err) {
    if (token === seq) {
      error.value = errorMessage(err)
      result.value = null
    }
  } finally {
    if (token === seq) loading.value = false
  }
}

onMounted(async () => {
  document.title = '選股器：依量價、技術面與基本面篩選台股｜stock-market-heat'
  market.loadStocks()
  try {
    const res = await fetchScreenerFields()
    fields.value = res.fields
    presets.value = res.presets
  } catch (err) {
    setupError.value = errorMessage(err)
  }
})

watch(
  [applied, presets],
  ([q, list]) => {
    if (q) {
      draft.value = cloneQuery(q)
      search(q)
      return
    }
    // 沒有條件（或網址壞了）：預設套用「爆量長紅」，並寫進網址讓它可以分享
    const preset = list.find((p) => p.id === DEFAULT_PRESET)
    if (preset) router.replace({ query: { q: encodeQuery(preset.filter) } })
  },
  { immediate: true },
)

const activePreset = computed(() => {
  const q = applied.value
  if (!q) return null
  return presets.value.find((p) => sameConditions(p.filter.conditions, q.conditions))?.id ?? null
})

function applyPreset(p: ScreenerPreset) {
  // 保留目前的市場、產業與 ETF 範圍，只換條件
  const base = applied.value ?? DEFAULT_QUERY
  go({ ...cloneQuery(base), conditions: p.filter.conditions.map((c) => ({ ...c })) })
}

function onSort(field: string) {
  const q = applied.value
  if (!q) return
  const dir = q.sort.field === field && q.sort.dir === 'desc' ? 'asc' : 'desc'
  go({ ...cloneQuery(q), sort: { field, dir } })
}

function clearAll() {
  draft.value = cloneQuery(DEFAULT_QUERY)
}

// ---------- 顯示欄位：條件與排序用到的欄位預設打開 ----------
const shownColumns = ref<Set<string>>(new Set())
watch(
  applied,
  (q) => {
    const set = new Set(q?.conditions.map((c) => c.field) ?? [])
    if (q && !['attention', 'close', 'change_pct'].includes(q.sort.field)) set.add(q.sort.field)
    set.delete('change_pct') // 漲跌幅本來就在表格裡
    set.delete('close')
    set.delete('attention')
    shownColumns.value = set
  },
  { immediate: true },
)
const optionalColumns = computed(() =>
  fields.value.filter((f) => !['close', 'change_pct', 'attention'].includes(f.field)),
)
const metricColumns = computed(() => optionalColumns.value.filter((f) => shownColumns.value.has(f.field)))
function toggleColumn(field: string, on: boolean) {
  const set = new Set(shownColumns.value)
  if (on) set.add(field)
  else set.delete(field)
  shownColumns.value = set
}

// ---------- 已套用條件的標籤 ----------
const chips = computed(() => {
  const q = applied.value
  if (!q) return []
  const out = [q.market.map((m) => (m === 'TSE' ? '上市' : '上櫃')).join('、')]
  if (q.industry.length) {
    const names = industries.value.filter((i) => q.industry.includes(i.code)).map((i) => i.name)
    out.push(names.length ? names.join('、') : `${q.industry.length} 個產業`)
  }
  if (q.includeEtf) out.push('含 ETF')
  for (const c of q.conditions) out.push(formatCondition(c, byField.value.get(c.field)))
  return out
})

// ---------- 分享與我的策略 ----------
const copied = ref(false)
async function copyLink() {
  try {
    await navigator.clipboard.writeText(window.location.href)
    copied.value = true
    setTimeout(() => (copied.value = false), 2000)
  } catch {
    window.prompt('複製這個網址', window.location.href)
  }
}

const notice = ref<string | null>(null)

/** M7：AI 把描述轉成的條件直接套用，並顯示 AI 的理解 */
const aiResult = ref<{ q: string; explanation: string } | null>(null)
const aiExplanation = computed(() => {
  // 使用者之後自己改了條件，AI 的說明就不再適用
  const current = applied.value ? encodeQuery(applied.value) : null
  return aiResult.value && aiResult.value.q === current ? aiResult.value.explanation : null
})
function applyAiFilter(filter: ScreenerQuery, explanation: string) {
  aiResult.value = { q: encodeQuery(filter), explanation }
  go(filter)
}
function saveStrategy(name: string) {
  const s = strategies.add(name, draft.value)
  notice.value = `已儲存策略「${s.name}」`
  setTimeout(() => (notice.value = null), 2500)
}
</script>

<template>
  <main class="mx-auto w-full max-w-6xl space-y-5 px-4 py-8">
    <div class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="flex items-center gap-2 text-xs font-bold tracking-[0.18em] text-brand-600 dark:text-brand-100">
          <Filter :size="14" />STOCK SCREENER
        </p>
        <h1 class="mt-2 text-3xl font-bold tracking-tight">找出符合你策略的股票</h1>
        <p class="mt-1 text-sm text-neutral-500">
          從全市場{{
            commonCount ? `約 ${commonCount.toLocaleString()} 檔` : ''
          }}普通股中，依量價、技術面與基本面快速篩選。
        </p>
      </div>
      <details class="group relative">
        <summary class="card flex cursor-pointer list-none items-center gap-2 px-4 py-2.5 text-sm font-semibold">
          <Bookmark :size="16" />我的策略
          <span v-if="strategies.items.length" class="text-xs text-neutral-500">{{ strategies.items.length }}</span>
        </summary>
        <div
          class="absolute right-0 z-20 mt-2 w-72 rounded-xl border border-neutral-200 bg-white p-2 shadow-lg dark:border-neutral-700 dark:bg-neutral-900"
        >
          <p v-if="!strategies.items.length" class="px-2 py-3 text-sm text-neutral-500">
            還沒有儲存的策略。設定好條件後按「儲存這組策略」。
          </p>
          <ul v-else>
            <li v-for="s in strategies.items" :key="s.id" class="flex items-center gap-2">
              <button
                type="button"
                class="min-w-0 flex-1 truncate rounded-lg px-2 py-2 text-left text-sm hover:bg-neutral-50 dark:hover:bg-neutral-800"
                @click="go(s.query)"
              >
                {{ s.name }}
              </button>
              <button
                type="button"
                :aria-label="`刪除策略 ${s.name}`"
                class="rounded-md p-1.5 text-neutral-400 hover:text-up"
                @click="strategies.remove(s.id)"
              >
                <Trash2 :size="15" />
              </button>
            </li>
          </ul>
        </div>
      </details>
    </div>

    <p v-if="setupError" role="alert" class="card px-4 py-6 text-center font-semibold">{{ setupError }}</p>

    <TextToFilter @apply="applyAiFilter" />

    <section class="overflow-hidden rounded-2xl bg-ink p-4 text-white" aria-label="快速套用策略">
      <div class="flex gap-3 overflow-x-auto pb-1">
        <div class="flex shrink-0 items-center gap-3 pr-2">
          <span class="grid size-9 place-items-center rounded-lg bg-white/10"><Zap :size="18" /></span>
          <div>
            <p class="font-semibold">快速套用策略</p>
            <p class="text-xs text-white/60">一鍵帶入常用條件</p>
          </div>
        </div>
        <button
          v-for="p in presets"
          :key="p.id"
          type="button"
          :aria-pressed="activePreset === p.id"
          class="w-40 shrink-0 rounded-xl border px-3 py-2.5 text-left transition"
          :class="
            activePreset === p.id
              ? 'border-brand-100 bg-brand-500/40'
              : 'border-white/15 bg-white/5 hover:border-white/40 hover:bg-white/10'
          "
          @click="applyPreset(p)"
        >
          <span class="flex items-start justify-between gap-1">
            <span class="font-semibold">{{ p.name }}</span>
            <span class="text-[10px] text-white/60">{{ p.tag }}</span>
          </span>
          <span class="mt-1 block truncate text-[11px] text-white/60">{{ p.description }}</span>
        </button>
      </div>
    </section>

    <div class="grid grid-cols-[minmax(0,1fr)] items-start gap-5 lg:grid-cols-[22rem_minmax(0,1fr)]">
      <ConditionEditor
        v-model="draft"
        :fields="fields"
        :industries="industries"
        @apply="go(draft)"
        @save="saveStrategy"
        @clear="clearAll"
      />

      <section class="card min-w-0 overflow-hidden" aria-labelledby="result-title">
        <div class="flex flex-wrap items-center justify-between gap-3 px-5 pt-5">
          <h2 id="result-title" class="text-lg font-bold">
            篩選結果
            <span v-if="result" class="ml-1 text-sm font-semibold text-brand-600 dark:text-brand-100"
              >共 {{ result.total.toLocaleString() }} 筆符合</span
            >
          </h2>
          <AsOfNote v-if="result" :as-of="result.asOf" />
          <div class="flex gap-2">
            <details class="group relative">
              <summary
                class="flex cursor-pointer list-none items-center gap-1.5 rounded-xl border border-neutral-200 px-3 py-2 text-sm font-semibold dark:border-neutral-700"
              >
                <Columns3 :size="15" />顯示欄位
              </summary>
              <div
                class="absolute right-0 z-20 mt-2 max-h-72 w-56 overflow-y-auto rounded-xl border border-neutral-200 bg-white p-2 shadow-lg dark:border-neutral-700 dark:bg-neutral-900"
              >
                <label
                  v-for="f in optionalColumns"
                  :key="f.field"
                  class="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-neutral-50 dark:hover:bg-neutral-800"
                >
                  <input
                    type="checkbox"
                    class="size-4 accent-brand-600"
                    :checked="shownColumns.has(f.field)"
                    @change="toggleColumn(f.field, ($event.target as HTMLInputElement).checked)"
                  />
                  {{ f.label }}
                </label>
              </div>
            </details>
            <button
              type="button"
              class="flex items-center gap-1.5 rounded-xl border border-neutral-200 px-3 py-2 text-sm font-semibold dark:border-neutral-700"
              @click="copyLink"
            >
              <Check v-if="copied" :size="15" class="text-brand-600" />
              <Copy v-else :size="15" />{{ copied ? '已複製網址' : '複製分享網址' }}
            </button>
          </div>
        </div>

        <ul v-if="chips.length" class="flex flex-wrap gap-1.5 px-5 pt-3" aria-label="已套用條件">
          <li
            v-for="chip in chips"
            :key="chip"
            class="rounded-full border border-neutral-200 bg-white px-3 py-1 text-xs dark:border-neutral-700 dark:bg-neutral-900"
          >
            {{ chip }}
          </li>
        </ul>
        <p v-if="aiExplanation" role="status" class="px-5 pt-3 text-sm text-neutral-600 dark:text-neutral-300">
          <span class="font-semibold text-brand-600 dark:text-brand-100">AI 的理解：</span>{{ aiExplanation }}
        </p>
        <p v-if="notice" role="status" class="px-5 pt-3 text-sm text-brand-600 dark:text-brand-100">{{ notice }}</p>

        <div class="mt-4">
          <div v-if="error" role="alert" class="px-5 pb-8 text-center">
            <p class="font-semibold">{{ error }}</p>
            <button
              v-if="applied"
              type="button"
              class="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
              @click="search(applied)"
            >
              <RotateCw :size="15" />重新載入
            </button>
          </div>
          <div
            v-else-if="loading && !result"
            class="mx-5 mb-5 h-64 animate-pulse rounded-xl bg-neutral-100 dark:bg-neutral-800"
          />
          <div v-else-if="result" :class="{ 'opacity-60 transition-opacity': loading }">
            <StockTable
              :rows="result.items"
              :metric-columns="metricColumns"
              :sort="applied?.sort ?? null"
              :link-query="typeof route.query.q === 'string' ? { q: route.query.q } : null"
              empty-text="沒有符合條件的股票，試著放寬條件"
              @sort="onSort"
            />
            <p v-if="result.total > result.items.length" class="px-5 py-3 text-xs text-neutral-500">
              最多顯示 {{ result.items.length }} 筆，共 {{ result.total.toLocaleString() }} 筆符合。
            </p>
          </div>
        </div>
      </section>
    </div>
  </main>
</template>
