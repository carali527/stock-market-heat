<script setup lang="ts">
import { Bell, ChevronRight } from 'lucide-vue-next'
import type { Announcement } from '@/api/types'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.5 公司公告：日期、主旨，連到站內公告頁（§8.0）
defineProps<{ items: Announcement[] }>()
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="公司公告" :icon="Bell" />
    <p v-if="!items.length" class="mt-4 text-sm text-neutral-500">近期沒有重大訊息。</p>
    <ul v-else class="mt-3 divide-y divide-neutral-200 dark:divide-neutral-800">
      <li v-for="a in items" :key="a.id">
        <RouterLink :to="a.path" class="group flex items-start gap-4 py-3 text-sm">
          <span class="w-12 shrink-0 text-xs text-neutral-500 tabular-nums">{{
            a.date.slice(5).replace('-', '/')
          }}</span>
          <span class="flex-1 group-hover:underline">{{ a.subject }}</span>
          <ChevronRight :size="16" class="mt-0.5 shrink-0 text-neutral-400" />
        </RouterLink>
      </li>
    </ul>
  </section>
</template>
