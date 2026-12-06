<script setup lang="ts">
import { Activity, Clock } from 'lucide-vue-next'
import { computed, onMounted, reactive, ref } from 'vue'
import { errorMessage } from '@/api/client'
import { fetchYahoo } from '@/api/market'
import type { YahooRanking, YahooRankType } from '@/api/types'
import { formatPct, formatTime, trendClass } from '@/utils/format'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.2：盤中熱門（Yahoo）。首頁主要資料之後再非同步載入；失敗時只有這個區塊顯示錯誤
const LISTS: { type: YahooRankType; label: string }[] = [
  { type: 'volume', label: '成交量' },
  { type: 'change-up', label: '漲幅' },
]
const SHOW = 10

const active = ref<YahooRankType>('volume')
const state = reactive<Record<YahooRankType, { data: YahooRanking | null; error: string | null }>>({
  volume: { data: null, error: null },
  'change-up': { data: null, error: null },
})
const current = computed(() => state[active.value])

onMounted(() => {
  for (const { type } of LISTS) {
    fetchYahoo(type)
      .then((data) => (state[type].data = data))
      .catch((err) => (state[type].error = errorMessage(err)))
  }
})
</script>

<template>
  <section class="card flex flex-col p-5">
    <SectionHeader title="盤中熱門" subtitle="上市排行" :icon="Activity">
      <span
        class="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
        >來源 Yahoo</span
      >
    </SectionHeader>
    <div role="tablist" aria-label="盤中熱門類別" class="mt-3 flex gap-1 text-xs">
      <button
        v-for="l in LISTS"
        :key="l.type"
        type="button"
        role="tab"
        :aria-selected="active === l.type"
        class="rounded-md px-2.5 py-1"
        :class="
          active === l.type
            ? 'bg-brand-50 font-semibold text-brand-700 dark:bg-brand-700/25 dark:text-brand-100'
            : 'text-neutral-500 hover:text-neutral-800 dark:hover:text-neutral-200'
        "
        @click="active = l.type"
      >
        {{ l.label }}
      </button>
    </div>

    <p v-if="current.error" role="alert" class="mt-4 text-sm text-neutral-500">{{ current.error }}</p>
    <p v-else-if="!current.data" class="mt-4 text-sm text-neutral-400">載入中…</p>
    <ol v-else class="mt-2 text-sm">
      <li
        v-for="(item, i) in current.data.items.slice(0, SHOW)"
        :key="item.symbol"
        class="flex items-center gap-3 py-1.5"
      >
        <span class="w-4 text-xs text-neutral-400 tabular-nums">{{ i + 1 }}</span>
        <RouterLink :to="`/stocks/${item.symbol}`" class="min-w-0 flex-1 truncate font-semibold hover:underline">
          {{ item.name }} <span class="text-xs font-normal text-neutral-500">{{ item.symbol }}</span>
        </RouterLink>
        <span class="font-semibold tabular-nums" :class="trendClass(item.changePct)">{{
          formatPct(item.changePct)
        }}</span>
      </li>
    </ol>
    <p class="mt-auto flex items-center justify-end gap-1 pt-3 text-xs text-neutral-500">
      <Clock :size="13" />盤中資料<template v-if="current.data">
        · {{ formatTime(current.data.fetchedAt) }} 更新</template
      >
    </p>
  </section>
</template>
