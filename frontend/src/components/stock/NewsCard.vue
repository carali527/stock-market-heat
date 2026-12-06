<script setup lang="ts">
import { ExternalLink, Newspaper } from 'lucide-vue-next'
import type { NewsItem } from '@/api/types'
import { formatRelative } from '@/utils/format'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.5 市場新聞：Yahoo股市 RSS，沒有個股標記，所以顯示的是同一批市場新聞（ADR 0016）
defineProps<{ initial: NewsItem[] }>()
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="市場新聞" :icon="Newspaper" />
    <p v-if="!initial.length" class="mt-4 text-sm text-neutral-500">目前沒有新聞。</p>
    <ul v-else class="mt-3 divide-y divide-neutral-200 dark:divide-neutral-800">
      <li v-for="n in initial" :key="n.newsId">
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
    <p class="mt-3 text-xs text-neutral-500">資料來源：Yahoo股市。以下是市場新聞，不是此股票的個別新聞。</p>
  </section>
</template>
