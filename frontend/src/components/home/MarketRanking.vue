<script setup lang="ts">
import { ArrowRight, Gauge, TriangleAlert } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import type { RankingKey, StockRow } from '@/api/types'
import { ATTENTION_HELP } from '@/utils/format'
import SectionHeader from '../SectionHeader.vue'
import StockTable from '../StockTable.vue'

// SPEC §3.2：關注度排行與各排行合併成一個區塊，關注度為預設分頁。
// 每個分頁最多 30 檔，預設顯示 6 檔；ETF 只出現在 ETF 分頁（§15.8）
const props = defineProps<{
  attentionTop: StockRow[]
  rankings: Record<RankingKey, StockRow[]>
  newsDegraded: boolean
}>()

type TabKey = 'attention' | RankingKey
const TABS: { key: TabKey; label: string; extra: 'value' | 'volumeRatio' | null }[] = [
  { key: 'attention', label: '關注度', extra: null },
  { key: 'gainers', label: '漲幅', extra: null },
  { key: 'losers', label: '跌幅', extra: null },
  { key: 'value', label: '成交值', extra: 'value' },
  { key: 'volumeSurge', label: '爆量', extra: 'volumeRatio' },
  { key: 'etf', label: 'ETF', extra: 'value' },
]
const ETF_SORTS = [
  { key: 'value', label: '依成交值' },
  { key: 'changePct', label: '依漲跌幅' },
  { key: 'volumeRatio5d', label: '依量比' },
] as const
type EtfSort = (typeof ETF_SORTS)[number]['key']

const DEFAULT_COUNT = 6
const active = ref<TabKey>('attention')
const etfSort = ref<EtfSort>('value')
const expanded = ref(false)
watch(active, () => (expanded.value = false))

const rows = computed(() => {
  if (active.value === 'attention') return props.attentionTop
  const list = props.rankings[active.value] ?? []
  if (active.value !== 'etf') return list
  const key = etfSort.value
  return [...list].sort((a, b) => (b[key] ?? -Infinity) - (a[key] ?? -Infinity))
})
const visible = computed(() => (expanded.value ? rows.value : rows.value.slice(0, DEFAULT_COUNT)))
const extra = computed(() => {
  if (active.value === 'etf') return etfSort.value === 'volumeRatio5d' ? 'volumeRatio' : 'value'
  return TABS.find((t) => t.key === active.value)!.extra
})
const emptyText = computed(() => (active.value === 'attention' ? '資料不足，暫時沒有關注度排行。' : '沒有資料'))
</script>

<template>
  <section class="card overflow-hidden">
    <div class="px-5 pt-5">
      <SectionHeader title="市場排行" subtitle="找出今天資金與話題集中的個股" :icon="Gauge">
        <button
          v-if="rows.length > DEFAULT_COUNT"
          type="button"
          class="flex items-center gap-1 text-sm font-semibold text-brand-600 hover:underline dark:text-brand-100"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收合' : `查看全部 ${rows.length} 檔`
          }}<ArrowRight :size="15" :class="expanded ? '-rotate-90' : ''" />
        </button>
      </SectionHeader>

      <div class="mt-3 flex flex-wrap items-end justify-between gap-2">
        <div role="tablist" aria-label="排行類別" class="flex gap-1 overflow-x-auto text-sm">
          <button
            v-for="t in TABS"
            :key="t.key"
            type="button"
            role="tab"
            :aria-selected="active === t.key"
            class="border-b-2 px-3 py-2 whitespace-nowrap"
            :class="
              active === t.key
                ? 'border-brand-600 font-semibold text-brand-700 dark:border-brand-100 dark:text-brand-100'
                : 'border-transparent text-neutral-500 hover:text-neutral-800 dark:hover:text-neutral-200'
            "
            @click="active = t.key"
          >
            {{ t.label }}
          </button>
        </div>
        <label v-if="active === 'etf'" class="mb-1.5 flex items-center gap-2 text-xs text-neutral-500">
          <span class="sr-only">ETF 排序</span>
          <select
            v-model="etfSort"
            class="rounded-lg border border-neutral-200 bg-white px-2 py-1 dark:border-neutral-700 dark:bg-neutral-900"
          >
            <option v-for="s in ETF_SORTS" :key="s.key" :value="s.key">{{ s.label }}</option>
          </select>
        </label>
        <p v-else-if="active !== 'attention'" class="mb-2 text-xs text-neutral-500">不含 ETF</p>
        <p v-else class="mb-2 max-w-md text-xs text-neutral-500">{{ ATTENTION_HELP }}</p>
      </div>
    </div>

    <p
      v-if="active === 'attention' && props.newsDegraded"
      role="status"
      class="flex items-center gap-2 bg-amber-50 px-5 py-2 text-xs text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
    >
      <TriangleAlert :size="14" />新聞來源暫時無法取得，分數僅依量價計算
    </p>

    <div role="tabpanel">
      <StockTable :rows="visible" :extra="extra" :show-level="active === 'attention'" :empty-text="emptyText" />
    </div>
  </section>
</template>
