<script setup lang="ts">
import { computed, onMounted } from 'vue'
import { useMarketStore } from '@/stores/market'
import { MARKET_STATUS_LABELS, formatDate, formatPct, formatPrice } from '@/utils/format'

// SPEC §3.1：每一頁都有。市場狀態以後端 marketStatus 為準；指數是資料日期的收盤值
const market = useMarketStore()
const data = computed(() => market.latest ?? market.overview)

function tone(value: number | null) {
  if (value == null || value === 0) return 'text-neutral-300'
  return value > 0 ? 'text-[#ff6b6b]' : 'text-[#3ccf91]'
}

onMounted(() => market.ensureLatest())
</script>

<template>
  <div class="bg-ink text-sm text-neutral-200">
    <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-6 gap-y-1 px-4 py-2">
      <template v-if="data">
        <span class="flex items-center gap-2">
          <span
            class="size-2 rounded-full"
            :class="data.marketStatus === 'open' ? 'animate-pulse bg-[#ff6b6b]' : 'bg-[#3ccf91]'"
          />
          {{ MARKET_STATUS_LABELS[data.marketStatus] }}
        </span>
        <span v-for="idx in data.indices" :key="idx.code" class="tabular-nums">
          <span class="text-neutral-400">{{ idx.name }}</span>
          <span class="ml-2 font-semibold" :class="tone(idx.changePct)">{{ formatPrice(idx.close) }}</span>
          <span class="ml-1.5" :class="tone(idx.changePct)">{{ formatPct(idx.changePct) }}</span>
        </span>
        <span class="ml-auto text-neutral-400">資料截至 {{ formatDate(data.asOf) }} 收盤</span>
      </template>
      <span v-else class="text-neutral-400">行情載入中…</span>
    </div>
  </div>
</template>
