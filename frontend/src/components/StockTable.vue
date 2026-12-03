<script setup lang="ts">
import { ArrowDown, ArrowUp } from 'lucide-vue-next'
import { computed } from 'vue'
import type { ScreenerField, StockRow } from '@/api/types'
import {
  ATTENTION_PARTS,
  formatMetric,
  formatPct,
  formatPrice,
  formatRatio,
  formatValueYi,
  trendClass,
} from '@/utils/format'
import AttentionBars from './AttentionBars.vue'
import AttentionScore from './AttentionScore.vue'
import WatchStar from './WatchStar.vue'

// SPEC §3.2：所有排行都用同一種列格式。
// 欄位：排名、名稱、代碼、產業、收盤、漲跌幅、關注度、三項組成、最新新聞標題、★
// 選股器另外可以加上篩選欄位的數值（metrics），並用表頭排序（由後端重新查詢）
type Row = StockRow & { metrics?: Record<string, number | boolean | null> }
type Sort = { field: string; dir: 'asc' | 'desc' }

const props = withDefaults(
  defineProps<{
    rows: Row[]
    extra?: 'value' | 'volumeRatio' | null
    showLevel?: boolean
    emptyText?: string
    metricColumns?: ScreenerField[]
    sort?: Sort | null
    /** 選股器：個股連結帶上篩選條件，個股頁的 AI 才能解讀「為何符合篩選條件」 */
    linkQuery?: Record<string, string> | null
  }>(),
  { extra: null, showLevel: false, emptyText: '沒有資料', metricColumns: () => [], sort: null, linkQuery: null },
)
const emit = defineEmits<{ sort: [field: string] }>()

const sortable = computed(() => props.sort !== null)
const columnCount = computed(() => 9 + (props.extra ? 1 : 0) + props.metricColumns.length)

function ariaSort(field: string) {
  if (props.sort?.field !== field) return undefined
  return props.sort.dir === 'asc' ? 'ascending' : 'descending'
}
</script>

<template>
  <div class="overflow-x-auto">
    <table class="w-full text-sm" :class="props.metricColumns.length ? 'min-w-[1040px]' : 'min-w-[880px]'">
      <thead>
        <tr
          class="border-y border-neutral-200 bg-neutral-50 text-left text-xs text-neutral-500 dark:border-neutral-800 dark:bg-neutral-900/60"
        >
          <th class="w-12 py-2.5 pr-2 pl-5 font-medium">#</th>
          <th class="py-2.5 pr-3 font-medium">股票</th>
          <th
            v-for="col in [
              { field: 'close', label: '收盤' },
              { field: 'change_pct', label: '漲跌幅' },
            ]"
            :key="col.field"
            class="py-2.5 pr-3 text-right font-medium"
            :aria-sort="ariaSort(col.field)"
          >
            <button
              v-if="sortable"
              type="button"
              class="inline-flex items-center gap-0.5"
              @click="emit('sort', col.field)"
            >
              {{ col.label }}
              <ArrowDown v-if="props.sort?.field === col.field && props.sort.dir === 'desc'" :size="12" />
              <ArrowUp v-else-if="props.sort?.field === col.field" :size="12" />
            </button>
            <template v-else>{{ col.label }}</template>
          </th>
          <th v-if="props.extra === 'value'" class="py-2.5 pr-3 text-right font-medium">成交值</th>
          <th v-if="props.extra === 'volumeRatio'" class="py-2.5 pr-3 text-right font-medium">量比</th>
          <th
            v-for="col in props.metricColumns"
            :key="col.field"
            class="py-2.5 pr-3 text-right font-medium whitespace-nowrap"
            :aria-sort="ariaSort(col.field)"
          >
            <button
              v-if="sortable"
              type="button"
              class="inline-flex items-center gap-0.5"
              @click="emit('sort', col.field)"
            >
              {{ col.label }}
              <ArrowDown v-if="props.sort?.field === col.field && props.sort.dir === 'desc'" :size="12" />
              <ArrowUp v-else-if="props.sort?.field === col.field" :size="12" />
            </button>
            <template v-else>{{ col.label }}</template>
          </th>
          <th class="py-2.5 pr-3 pl-2 font-medium" :aria-sort="ariaSort('attention')">
            <button
              v-if="sortable"
              type="button"
              class="inline-flex items-center gap-0.5"
              @click="emit('sort', 'attention')"
            >
              關注度
              <ArrowDown v-if="props.sort?.field === 'attention' && props.sort.dir === 'desc'" :size="12" />
              <ArrowUp v-else-if="props.sort?.field === 'attention'" :size="12" />
            </button>
            <template v-else>關注度</template>
          </th>
          <th class="py-2.5 pr-3 font-medium">
            <span class="flex items-center gap-2">
              分數組成
              <span v-for="p in ATTENTION_PARTS" :key="p.key" class="flex items-center gap-1 text-[10px] font-normal">
                <span class="size-1.5 rounded-full" :class="p.color" />{{ p.label }}
              </span>
            </span>
          </th>
          <th class="py-2.5 pr-3 font-medium">最新消息</th>
          <th class="relative w-12 py-2.5 pr-4 font-medium"><span class="sr-only">自選</span></th>
        </tr>
      </thead>
      <tbody>
        <tr v-if="!props.rows.length">
          <td :colspan="columnCount" class="py-8 text-center text-neutral-500">{{ props.emptyText }}</td>
        </tr>
        <tr
          v-for="(row, i) in props.rows"
          :key="row.symbol"
          class="border-b border-neutral-100 last:border-0 hover:bg-neutral-50 dark:border-neutral-800/60 dark:hover:bg-neutral-800/40"
        >
          <td class="py-3 pr-2 pl-5">
            <span
              v-if="i < 3"
              class="grid size-6 place-items-center rounded-md bg-ink text-xs font-semibold text-white dark:bg-neutral-700"
              >{{ i + 1 }}</span
            >
            <span v-else class="pl-2 text-neutral-500 tabular-nums">{{ i + 1 }}</span>
          </td>
          <td class="py-3 pr-3 whitespace-nowrap">
            <RouterLink
              :to="{ path: `/stocks/${row.symbol}`, query: props.linkQuery ?? undefined }"
              class="font-semibold hover:underline"
              >{{ row.name }}</RouterLink
            >
            <p class="text-xs text-neutral-500">
              {{ row.symbol }} · {{ row.isEtf ? 'ETF' : (row.industryName ?? '—') }}
            </p>
          </td>
          <td class="py-3 pr-3 text-right font-semibold tabular-nums">{{ formatPrice(row.close) }}</td>
          <td class="py-3 pr-3 text-right font-medium tabular-nums" :class="trendClass(row.changePct)">
            {{ formatPct(row.changePct) }}
          </td>
          <td v-if="props.extra === 'value'" class="py-3 pr-3 text-right tabular-nums">
            {{ formatValueYi(row.value) }}
          </td>
          <td v-if="props.extra === 'volumeRatio'" class="py-3 pr-3 text-right tabular-nums">
            {{ formatRatio(row.volumeRatio5d) }}
          </td>
          <td v-for="col in props.metricColumns" :key="col.field" class="py-3 pr-3 text-right tabular-nums">
            {{ formatMetric(row.metrics?.[col.field], col) }}
          </td>
          <td class="py-3 pr-3 pl-2 whitespace-nowrap">
            <span v-if="row.isEtf" class="text-xs text-neutral-400">不計分</span>
            <AttentionScore v-else :score="row.attention" :show-level="props.showLevel" />
          </td>
          <td class="py-3 pr-3"><AttentionBars :parts="row.attentionParts" /></td>
          <td class="max-w-72 truncate py-3 pr-3">
            <a
              v-if="row.latestNews"
              :href="row.latestNews.url"
              target="_blank"
              rel="noopener noreferrer nofollow"
              :title="row.latestNews.title"
              class="text-neutral-600 hover:underline dark:text-neutral-300"
              >{{ row.latestNews.title }}</a
            >
            <span v-else class="text-neutral-400">—</span>
          </td>
          <td class="py-3 pr-4"><WatchStar :symbol="row.symbol" :name="row.name" /></td>
        </tr>
      </tbody>
    </table>
  </div>
</template>
