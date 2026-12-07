<script setup lang="ts">
import { ChevronRight, Info, Sparkles } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import type { AiSummary } from '@/api/types'
import { formatDate } from '@/utils/format'

// SPEC §3.2：預先產生的市場解讀，預設只顯示前兩段，可以展開全文。依快照的資料日期
const props = defineProps<{ summary: AiSummary; isHistory?: boolean; asOf: string }>()
const expanded = ref(false)
const sections = computed(() => props.summary.sections ?? [])
const visible = computed(() => (expanded.value ? sections.value : sections.value.slice(0, 2)))
</script>

<template>
  <section class="card relative flex flex-col overflow-hidden p-5">
    <div class="flex items-start justify-between gap-2">
      <div class="flex items-center gap-3">
        <span class="grid size-9 place-items-center rounded-lg bg-brand-600 text-white"><Sparkles :size="18" /></span>
        <div>
          <h2 class="text-lg font-bold">市場解讀</h2>
          <p class="text-xs text-neutral-500">AI 根據 {{ formatDate(props.asOf) }} 收盤的盤後資料預先產生</p>
        </div>
      </div>
      <span
        class="rounded-full bg-brand-50 px-2.5 py-1 text-xs font-medium text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
        >AI 摘要</span
      >
    </div>

    <template v-if="props.summary.status === 'ready' && sections.length">
      <div class="mt-4 space-y-3 text-sm leading-relaxed text-neutral-700 dark:text-neutral-300">
        <p v-for="s in visible" :key="s.title">
          <strong class="text-neutral-900 dark:text-neutral-100">{{ s.title }}：</strong>{{ s.text }}
        </p>
      </div>
      <div class="mt-auto flex flex-wrap items-end justify-between gap-2 pt-4">
        <button
          v-if="sections.length > 2"
          type="button"
          class="flex items-center text-sm font-semibold text-brand-600 hover:underline dark:text-brand-100"
          @click="expanded = !expanded"
        >
          {{ expanded ? '收合解讀' : '展開完整解讀' }}<ChevronRight :size="16" :class="expanded ? '-rotate-90' : ''" />
        </button>
        <span class="ml-auto flex items-center gap-1 text-xs text-neutral-500">
          <Info :size="13" />僅為資料解讀，不構成投資建議
        </span>
      </div>
    </template>
    <p v-else class="mt-4 text-sm text-neutral-500">
      <!-- 歷史日期（例如回補的日期）沒有預先產生的解讀，不會再「產生中」 -->
      {{
        props.summary.status === 'pending'
          ? props.isHistory
            ? '這一天沒有市場解讀'
            : '解讀產生中'
          : '解讀暫時無法產生'
      }}
    </p>
  </section>
</template>
