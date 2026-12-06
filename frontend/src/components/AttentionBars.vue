<script setup lang="ts">
import type { AttentionParts } from '@/api/types'
import { ATTENTION_PARTS, formatAttention } from '@/utils/format'

// SPEC §3.2：兩項組成（成交量、漲跌幅）的小條圖，正值往右、負值往左，旁邊標出數值；兩項相加等於總分
const props = defineProps<{ parts: AttentionParts | null }>()

/** 單項貢獻的上限約 ±2.0（權重 0.67 × z 上限 3），以此換算條長 */
const SCALE = 2.0

function width(value: number) {
  return `${Math.min(Math.abs(value) / SCALE, 1) * 50}%`
}
</script>

<template>
  <div v-if="props.parts" class="grid w-40 gap-1 text-[11px] leading-none">
    <div v-for="item in ATTENTION_PARTS" :key="item.key" class="flex items-center gap-1.5" :title="item.label">
      <span class="relative h-1.5 flex-1 rounded-full bg-neutral-100 dark:bg-neutral-800">
        <span class="absolute top-[-2px] left-1/2 h-2.5 w-px bg-neutral-300 dark:bg-neutral-600" />
        <span
          class="absolute top-0 h-1.5 rounded-full"
          :class="item.color"
          :style="
            props.parts[item.key] >= 0
              ? { left: '50%', width: width(props.parts[item.key]) }
              : { right: '50%', width: width(props.parts[item.key]) }
          "
        />
      </span>
      <span class="w-7 shrink-0 text-right text-neutral-500 tabular-nums">{{
        formatAttention(props.parts[item.key])
      }}</span>
    </div>
  </div>
  <span v-else class="text-xs text-neutral-400">—</span>
</template>
