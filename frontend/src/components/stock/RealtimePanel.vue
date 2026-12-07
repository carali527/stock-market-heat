<script setup lang="ts">
import { Radio, TriangleAlert } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, watch } from 'vue'
import { useCandles } from '@/composables/useKline'
import { useRealtime } from '@/realtime'
import { useMarketStore } from '@/stores/market'
import { formatLots, formatPct, formatPrice, formatTime, trendClass } from '@/utils/format'
import LineChart from './LineChart.vue'

// SPEC §3.5 即時分頁：盤中以 WebSocket 即時更新；收盤後、名額已滿、訂閱失敗時改用 REST 分 K 並標示原因
const props = defineProps<{
  symbol: string
  /** 快照的資料日期、收盤價、漲跌，用來決定分 K 要和哪一天的收盤價比較 */
  asOf: string
  snapshotClose: number | null
  snapshotChange: number | null
}>()

const market = useMarketStore()
onMounted(() => market.ensureLatest())
const status = computed(() => market.latest?.marketStatus ?? null)
const marketOpen = computed(() => status.value === 'open')

const rt = useRealtime(() => (marketOpen.value ? props.symbol : ''))
const isLive = computed(() => marketOpen.value && rt.state.value === 'live' && rt.candles.value.length > 0)

// 非即時時用 REST 當日 1 分 K；盤中每 30 秒更新一次（後端分 K 盤中快取 30 秒）
const rest = useCandles(() => (isLive.value ? '' : props.symbol), '1', {})
let timer: ReturnType<typeof setInterval> | null = null
watch(
  () => marketOpen.value && !isLive.value,
  (poll) => {
    if (timer) clearInterval(timer)
    timer = poll ? setInterval(() => rest.reload(), 30_000) : null
  },
  { immediate: true },
)
onBeforeUnmount(() => timer && clearInterval(timer))

const candles = computed(() => (isLive.value ? rt.candles.value : rest.candles.value))
const last = computed(() => candles.value.at(-1) ?? null)
// 分 K 比快照新（例如今天收盤後、18:00 的 Job 還沒跑）：前一日收盤就是快照的收盤價；
// 同一天：用快照的收盤 − 漲跌
const prevClose = computed(() => {
  const day = last.value?.time.slice(0, 10)
  if (!day || props.snapshotClose == null) return null
  if (day > props.asOf) return props.snapshotClose
  return props.snapshotChange == null ? null : props.snapshotClose - props.snapshotChange
})
const change = computed(() => (last.value && prevClose.value ? last.value.close - prevClose.value : null))
const changePct = computed(() =>
  change.value != null && prevClose.value ? (change.value / prevClose.value) * 100 : null,
)
const dayVolume = computed(() => candles.value.reduce((sum, c) => sum + (c.volume ?? 0), 0))

const reason = computed(() => {
  if (isLive.value) return null
  if (!marketOpen.value) {
    if (status.value === 'pre_open') return '盤前，顯示最近一個交易日的分 K'
    if (status.value === 'closed_holiday') return '今日休市，顯示最近一個交易日的分 K'
    return '已收盤'
  }
  switch (rt.state.value) {
    case 'limited':
      return '本瀏覽器的即時名額已滿（最多 2 檔）'
    case 'full':
      return '即時訂閱已滿，已改用非即時資料'
    case 'offline':
      return '即時訂閱失敗，已改用非即時資料'
    default:
      return '即時連線中，暫時顯示非即時資料'
  }
})
</script>

<template>
  <section class="card p-5">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <p class="text-xs text-neutral-500">最新價</p>
        <p class="flex items-baseline gap-3">
          <span class="text-3xl font-bold tabular-nums">{{ formatPrice(last?.close) }}</span>
          <span class="font-semibold tabular-nums" :class="trendClass(change)">
            {{ change == null ? '' : `${change > 0 ? '+' : ''}${change.toFixed(2)}` }} {{ formatPct(changePct) }}
          </span>
        </p>
        <p v-if="last" class="text-xs text-neutral-500 tabular-nums">
          {{ formatTime(last.time) }} · 累計 {{ formatLots(dayVolume) }}
        </p>
      </div>
      <div class="flex flex-col items-end gap-1 text-xs">
        <span
          v-if="isLive"
          class="flex items-center gap-1.5 rounded-full bg-up/10 px-2.5 py-1 font-semibold text-up"
          role="status"
        >
          <Radio :size="13" class="animate-pulse" />即時
        </span>
        <span
          v-else
          class="flex items-center gap-1.5 rounded-full bg-amber-50 px-2.5 py-1 font-medium text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
          role="status"
        >
          <TriangleAlert :size="13" />非即時：{{ reason }}
        </span>
        <!-- SPEC §9.4：同一個瀏覽器只有一個分頁連線，其他分頁的行情由它轉送；兩種情況都是即時 -->
        <span v-if="isLive && rt.isOwner.value" class="text-neutral-500">由此分頁連線</span>
        <span v-else-if="isLive && rt.hasOtherOwner.value" class="text-neutral-500">透過其他分頁連線</span>
      </div>
    </div>

    <div class="mt-4">
      <p
        v-if="rest.error.value && !isLive && !candles.length"
        role="alert"
        class="grid h-[360px] place-items-center text-sm"
      >
        {{ rest.error.value }}
      </p>
      <p v-else-if="!candles.length" class="grid h-[360px] place-items-center text-sm text-neutral-500">
        {{ rest.loading.value ? '載入中…' : '目前沒有分 K 資料' }}
      </p>
      <template v-else>
        <!-- 重新整理失敗時保留上一次成功的圖，只標示更新失敗，不把整張圖換成錯誤文字 -->
        <p v-if="rest.error.value && !isLive" role="status" class="mb-2 text-xs text-amber-800 dark:text-amber-300">
          更新失敗：{{ rest.error.value }}（圖表是上一次成功的資料）
        </p>
        <LineChart :candles="candles" />
      </template>
    </div>
  </section>
</template>
