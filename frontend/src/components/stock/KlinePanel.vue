<script setup lang="ts">
import { Clock, RotateCw } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { RANGE_PRESETS, TIMEFRAMES, isoDate, useCandles, useKlineRange } from '@/composables/useKline'
import { isIntraday } from '@/utils/chart'
import CandleChart from './CandleChart.vue'

// SPEC §3.5 K 線分頁：日／週／月 K 與 1、5、15、30、60 分 K；可以選日期區間
const props = defineProps<{ symbol: string }>()

const today = isoDate(new Date())
const { tf, preset, day, range, setTimeframe, setCustom } = useKlineRange(today)
const { candles, loading, error, reload } = useCandles(() => props.symbol, tf, range)
const intraday = computed(() => isIntraday(tf.value))

const customFrom = ref('')
const customTo = ref(today)
function applyCustom() {
  if (customFrom.value && customTo.value && customFrom.value <= customTo.value)
    setCustom(customFrom.value, customTo.value)
}
function onPreset(event: Event) {
  const value = (event.target as HTMLSelectElement).value
  if (value === 'custom') {
    customFrom.value ||= range.value.from ?? ''
    preset.value = 'custom'
  } else preset.value = value as typeof preset.value
}
</script>

<template>
  <section class="card p-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div role="tablist" aria-label="K 線週期" class="flex flex-wrap gap-1 text-sm">
        <button
          v-for="t in TIMEFRAMES"
          :key="t.tf"
          type="button"
          role="tab"
          :aria-selected="tf === t.tf"
          class="rounded-lg px-2.5 py-1"
          :class="
            tf === t.tf
              ? 'bg-brand-600 font-semibold text-white'
              : 'text-neutral-600 hover:bg-neutral-100 dark:text-neutral-400 dark:hover:bg-neutral-800'
          "
          @click="setTimeframe(t.tf)"
        >
          {{ t.label }}
        </button>
      </div>

      <div class="flex flex-wrap items-center gap-2 text-sm">
        <Clock :size="15" class="text-neutral-400" />
        <template v-if="intraday">
          <label class="sr-only" for="kline-day">分 K 日期</label>
          <input
            id="kline-day"
            v-model="day"
            type="date"
            :max="today"
            class="rounded-lg border border-neutral-200 bg-white px-2 py-1 dark:border-neutral-700 dark:bg-neutral-900"
          />
          <span v-if="!day" class="text-xs text-neutral-500">預設為當日</span>
        </template>
        <template v-else>
          <select
            :value="preset"
            aria-label="K 線區間"
            class="rounded-lg border border-neutral-200 bg-white px-2 py-1 dark:border-neutral-700 dark:bg-neutral-900"
            @change="onPreset"
          >
            <option v-for="p in RANGE_PRESETS" :key="p.key" :value="p.key">{{ p.label }}</option>
            <option value="custom">自訂區間</option>
          </select>
          <template v-if="preset === 'custom'">
            <input
              v-model="customFrom"
              type="date"
              aria-label="開始日期"
              :max="customTo"
              class="rounded-lg border border-neutral-200 bg-white px-2 py-1 dark:border-neutral-700 dark:bg-neutral-900"
            />
            <span class="text-neutral-400">–</span>
            <input
              v-model="customTo"
              type="date"
              aria-label="結束日期"
              :max="today"
              class="rounded-lg border border-neutral-200 bg-white px-2 py-1 dark:border-neutral-700 dark:bg-neutral-900"
            />
            <button
              type="button"
              class="rounded-lg bg-brand-600 px-3 py-1 font-semibold text-white"
              @click="applyCustom"
            >
              套用
            </button>
          </template>
        </template>
      </div>
    </div>

    <div class="relative mt-4">
      <div v-if="error" role="alert" class="grid h-[440px] place-items-center text-center">
        <div>
          <p class="font-semibold">{{ error }}</p>
          <button
            type="button"
            class="mt-3 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
            @click="reload"
          >
            <RotateCw :size="15" />重新載入
          </button>
        </div>
      </div>
      <p v-else-if="!loading && !candles.length" class="grid h-[440px] place-items-center text-sm text-neutral-500">
        這個區間沒有 K 線資料
      </p>
      <CandleChart v-else :candles="candles" :intraday="intraday" :class="{ 'opacity-50': loading }" />
      <p v-if="loading" class="absolute inset-x-0 top-1/2 text-center text-sm text-neutral-500" aria-live="polite">
        K 線載入中…
      </p>
    </div>
  </section>
</template>
