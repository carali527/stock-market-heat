<script setup lang="ts">
import { ExternalLink, Newspaper, TriangleAlert } from 'lucide-vue-next'
import type { NewsItem } from '@/api/types'
import { formatRelative } from '@/utils/format'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.2 財經新聞：Yahoo股市 RSS 的標題與原文連結，只顯示、不計入關注度（ADR 0016）
defineProps<{ items: NewsItem[]; degraded: boolean }>()
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="財經新聞" :icon="Newspaper" />
    <p
      v-if="degraded && !items.length"
      role="status"
      class="mt-4 flex items-center gap-2 text-sm text-amber-800 dark:text-amber-300"
    >
      <TriangleAlert :size="14" />新聞列表暫時無法取得
    </p>
    <p v-else-if="!items.length" class="mt-4 text-sm text-neutral-500">今天沒有新聞。</p>
    <ul v-else class="mt-3 divide-y divide-neutral-200 dark:divide-neutral-800">
      <li v-for="n in items" :key="n.newsId">
        <a
          :href="n.url"
          target="_blank"
          rel="noopener noreferrer nofollow"
          class="group flex items-start gap-4 py-3 text-sm"
        >
          <span class="w-16 shrink-0 text-xs text-neutral-500" :title="n.publishedAt">{{
            formatRelative(n.publishedAt)
          }}</span>
          <span class="flex-1 group-hover:underline">{{ n.title }}</span>
          <ExternalLink :size="15" class="mt-0.5 shrink-0 text-neutral-400" />
        </a>
      </li>
    </ul>
    <p class="mt-3 text-xs text-neutral-500">資料來源：Yahoo股市。新聞沒有個股標記，不計入關注度。</p>
  </section>
</template>
