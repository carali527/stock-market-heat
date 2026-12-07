<script setup lang="ts">
import type { StockDetail } from '@/api/types'
import { ATTENTION_HELP, ATTENTION_PARTS, formatAttention } from '@/utils/format'
import AsOfNote from '../AsOfNote.vue'
import AttentionBars from '../AttentionBars.vue'

// SPEC §3.5 關注度卡：分數、排名、說明文字、兩項組成（大字分數加組成條，不用圓環）。依快照的資料日期
const props = defineProps<{ stock: StockDetail }>()

function tone(score: number | null) {
  if (score == null) return 'text-neutral-400'
  if (score >= 1) return 'text-up'
  if (score <= -1) return 'text-down'
  return 'text-neutral-900 dark:text-neutral-100'
}
</script>

<template>
  <section class="card p-5" aria-labelledby="attention-title">
    <div class="flex items-baseline justify-between gap-3">
      <h2 id="attention-title" class="text-sm font-semibold text-neutral-500">關注度</h2>
      <AsOfNote :as-of="props.stock.asOf" />
    </div>
    <div class="mt-2 flex items-end justify-between gap-3">
      <p class="text-4xl font-bold tabular-nums" :class="tone(props.stock.attention)" :title="ATTENTION_HELP">
        {{ props.stock.attention == null ? '—' : formatAttention(props.stock.attention) }}
      </p>
      <p v-if="props.stock.attentionRank" class="text-right">
        <span class="text-xs text-neutral-500">排名</span>
        <span class="block text-xl font-bold tabular-nums">#{{ props.stock.attentionRank }}</span>
      </p>
    </div>
    <p class="mt-1 text-sm font-medium">{{ props.stock.attentionLevel }}</p>
    <div class="mt-4">
      <AttentionBars :parts="props.stock.attentionParts" />
      <p class="mt-2 flex gap-3 text-[11px] text-neutral-500">
        <span v-for="p in ATTENTION_PARTS" :key="p.key" class="flex items-center gap-1">
          <span class="size-1.5 rounded-full" :class="p.color" />{{ p.label }}
        </span>
      </p>
    </div>
    <p class="mt-3 text-xs leading-relaxed text-neutral-500">{{ ATTENTION_HELP }}</p>
  </section>
</template>
