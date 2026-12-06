<script setup lang="ts">
import { ATTENTION_HELP, attentionLevel, formatAttention } from '@/utils/format'

// SPEC §3.2：直接顯示加權後的 z-score（帶正負號、一位小數），旁邊有分級文字，滑鼠移上去顯示說明
defineProps<{ score: number | null; showLevel?: boolean }>()

function pillClass(score: number) {
  if (score >= 1) return 'bg-up/10 text-up'
  if (score <= -1) return 'bg-down/10 text-down'
  return 'bg-neutral-100 text-neutral-700 dark:bg-neutral-800 dark:text-neutral-300'
}
</script>

<template>
  <span :title="ATTENTION_HELP" class="inline-flex cursor-help flex-col items-start gap-0.5">
    <span v-if="score == null" class="text-xs text-neutral-400">資料不足</span>
    <span v-else class="rounded-md px-1.5 py-0.5 text-sm font-semibold tabular-nums" :class="pillClass(score)">
      {{ formatAttention(score) }}
    </span>
    <span v-if="showLevel && score != null" class="text-[11px] whitespace-nowrap text-neutral-500">
      {{ attentionLevel(score) }}
    </span>
  </span>
</template>
