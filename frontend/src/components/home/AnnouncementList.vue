<script setup lang="ts">
import { Bell, ChevronRight } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import type { Announcement } from '@/api/types'
import AsOfNote from '../AsOfNote.vue'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.2：資料日期當天的重大訊息（代碼、名稱、主旨）和總則數，標示資料日期；和關注度分開。
// 連到站內公告頁，不深層連結到觀測站（§8.0）
const props = defineProps<{ asOf: string; total: number; items: Announcement[] }>()
const DEFAULT_COUNT = 6
const expanded = ref(false)
const visible = computed(() => (expanded.value ? props.items : props.items.slice(0, DEFAULT_COUNT)))
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="公司重大訊息" subtitle="不列入關注度計算" :icon="Bell">
      <div class="flex items-center gap-3">
        <AsOfNote :as-of="props.asOf" />
        <span class="text-sm text-neutral-500">共 {{ props.total }} 則</span>
      </div>
    </SectionHeader>
    <p v-if="!props.items.length" class="mt-4 text-sm text-neutral-500">沒有重大訊息。</p>
    <ul v-else class="mt-3 divide-y divide-neutral-200 dark:divide-neutral-800">
      <li v-for="a in visible" :key="a.id">
        <RouterLink :to="a.path" class="group flex items-start gap-4 py-3">
          <span class="w-10 shrink-0 pt-0.5 text-xs text-neutral-500 tabular-nums">{{ a.symbol }}</span>
          <span class="min-w-0 flex-1">
            <span class="block text-sm font-semibold">{{ a.name }}</span>
            <span class="line-clamp-2 text-xs text-neutral-600 group-hover:underline dark:text-neutral-400">{{
              a.subject
            }}</span>
          </span>
          <ChevronRight :size="16" class="mt-1 shrink-0 text-neutral-400" />
        </RouterLink>
      </li>
    </ul>
    <button
      v-if="props.items.length > DEFAULT_COUNT"
      type="button"
      class="mt-1 text-sm font-semibold text-brand-600 hover:underline dark:text-brand-100"
      @click="expanded = !expanded"
    >
      {{ expanded ? '收合' : `顯示全部 ${props.items.length} 則` }}
    </button>
  </section>
</template>
