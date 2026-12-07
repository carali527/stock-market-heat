<script setup lang="ts">
import { ChevronDown, Clock, RotateCw, TriangleAlert } from 'lucide-vue-next'
import { computed, onMounted, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import AiSummary from '@/components/home/AiSummary.vue'
import AnnouncementList from '@/components/home/AnnouncementList.vue'
import IndustryHeatmap from '@/components/home/IndustryHeatmap.vue'
import MarketSummary from '@/components/home/MarketSummary.vue'
import MarketNews from '@/components/home/MarketNews.vue'
import MarketRanking from '@/components/home/MarketRanking.vue'
import YahooHot from '@/components/home/YahooHot.vue'
import { useMarketStore } from '@/stores/market'
import { formatDate } from '@/utils/format'

// SPEC §3.2 熱度首頁；`?date=` 檢視歷史日期（§9.2）
const market = useMarketStore()
const route = useRoute()
const router = useRouter()

const requestedDate = computed(() => {
  const d = route.query.date
  return typeof d === 'string' && /^\d{4}-\d{2}-\d{2}$/.test(d) ? d : null
})
const ov = computed(() => market.overview)
const isHistory = computed(() => ov.value != null && !ov.value.isLatest)
const showSkeleton = computed(() => market.loading && !ov.value)

function load() {
  market.loadOverview(requestedDate.value)
}

function selectDate(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  router.push({ query: value === market.dates?.latest ? {} : { date: value } })
}

watch(requestedDate, load)
onMounted(() => {
  load()
  market.loadDates()
})

watch(
  () => ov.value?.asOf,
  (asOf) => {
    document.title = asOf
      ? `${isHistory.value ? `${formatDate(asOf)} ` : ''}台股盤後市場熱度｜stock-market-heat`
      : 'stock-market-heat｜台股盤後市場熱度'
  },
  { immediate: true },
)
</script>

<template>
  <main class="mx-auto w-full max-w-6xl space-y-5 px-4 py-8">
    <div class="flex flex-wrap items-end justify-between gap-4">
      <div>
        <p class="flex items-center gap-2 text-xs font-bold tracking-[0.18em] text-brand-600 dark:text-brand-100">
          <span class="h-px w-5 bg-current" />DAILY MARKET PULSE
        </p>
        <h1 class="mt-2 text-3xl font-bold tracking-tight">市場在關注什麼？</h1>
        <p class="mt-1 text-sm text-neutral-500">從產業、量價到新聞，一眼掌握台股盤後熱度。</p>
      </div>
      <label
        v-if="market.dates?.dates.length"
        class="card relative flex cursor-pointer items-center gap-2 px-4 py-2.5 text-sm font-semibold"
      >
        <Clock :size="16" />
        <span>{{ isHistory && ov ? formatDate(ov.asOf) : '查看歷史日期' }}</span>
        <ChevronDown :size="16" class="text-neutral-400" />
        <!-- 原生 select 疊在按鈕上：保有鍵盤與螢幕閱讀器操作 -->
        <select
          :value="ov?.asOf ?? market.dates.latest"
          aria-label="選擇資料日期"
          class="absolute inset-0 cursor-pointer opacity-0"
          @change="selectDate"
        >
          <option v-for="d in market.dates.dates" :key="d" :value="d">
            {{ formatDate(d) }}{{ d === market.dates.latest ? '（最新）' : '' }}
          </option>
        </select>
      </label>
    </div>

    <div
      v-if="isHistory && ov"
      role="status"
      class="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-200"
    >
      <span class="flex items-center gap-2"><Clock :size="15" />正在檢視 {{ formatDate(ov.asOf) }} 的資料</span>
      <RouterLink to="/" class="font-semibold underline">回到最新</RouterLink>
    </div>

    <div v-if="market.error" role="alert" class="card px-4 py-10 text-center">
      <TriangleAlert :size="28" class="mx-auto text-amber-500" />
      <p class="mt-2 font-semibold">{{ market.error }}</p>
      <div class="mt-4 flex justify-center gap-3 text-sm">
        <button
          type="button"
          class="flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 font-semibold text-white hover:bg-brand-700"
          @click="load"
        >
          <RotateCw :size="15" />重新載入
        </button>
        <RouterLink v-if="requestedDate" to="/" class="self-center underline">回到最新</RouterLink>
      </div>
    </div>

    <div v-else-if="showSkeleton" class="space-y-5" aria-busy="true" aria-label="載入中">
      <div class="grid gap-5 lg:grid-cols-2">
        <div class="h-56 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
        <div class="h-56 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
      </div>
      <div class="h-72 animate-pulse rounded-2xl bg-neutral-200 dark:bg-neutral-800" />
    </div>

    <template v-else-if="ov">
      <div class="space-y-5" :class="{ 'opacity-60 transition-opacity': market.loading }">
        <div class="grid gap-5 lg:grid-cols-2">
          <MarketSummary :overview="ov" />
          <AiSummary :summary="ov.aiSummary" :is-history="isHistory" :as-of="ov.asOf" />
        </div>
        <IndustryHeatmap :industries="ov.industries" :date="isHistory ? ov.asOf : null" :as-of="ov.asOf" />
        <MarketRanking :attention-top="ov.attentionTop" :rankings="ov.rankings" :as-of="ov.asOf" />
        <MarketNews :items="ov.news" :degraded="ov.degraded.news" />
        <div class="grid gap-5" :class="isHistory ? '' : 'lg:grid-cols-2'">
          <AnnouncementList :as-of="ov.asOf" :total="ov.announcements.total" :items="ov.announcements.items" />
          <!-- Yahoo 沒有歷史資料，檢視歷史日期時隱藏 -->
          <YahooHot v-if="!isHistory" />
        </div>
      </div>
    </template>
  </main>
</template>
