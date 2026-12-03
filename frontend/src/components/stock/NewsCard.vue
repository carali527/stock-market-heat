<script setup lang="ts">
import { ExternalLink, Newspaper } from 'lucide-vue-next'
import { ref, shallowRef } from 'vue'
import { errorMessage } from '@/api/client'
import { fetchStockNews } from '@/api/stocks'
import type { NewsItem } from '@/api/types'
import { formatRelative } from '@/utils/format'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.5 近期新聞：時間、標題、外部連結到鉅亨原文；「查看全部」可以分頁載入更多
const props = defineProps<{ symbol: string; initial: NewsItem[] }>()
const PAGE_SIZE = 20

const items = shallowRef<NewsItem[]>(props.initial)
const total = ref<number | null>(null)
const page = ref(0)
const loading = ref(false)
const error = ref<string | null>(null)

async function loadMore() {
  loading.value = true
  error.value = null
  try {
    const res = await fetchStockNews(props.symbol, page.value + 1, PAGE_SIZE)
    items.value = page.value === 0 ? res.items : [...items.value, ...res.items]
    total.value = res.total
    page.value = res.page
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

const hasMore = () => total.value == null || items.value.length < total.value
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="近期新聞" :icon="Newspaper">
      <button
        v-if="hasMore() && items.length"
        type="button"
        class="text-sm font-semibold text-brand-600 hover:underline disabled:opacity-50 dark:text-brand-100"
        :disabled="loading"
        @click="loadMore"
      >
        {{ loading ? '載入中…' : page === 0 ? '查看全部' : '載入更多' }}
      </button>
    </SectionHeader>
    <p v-if="!items.length" class="mt-4 text-sm text-neutral-500">近 30 天沒有標記這檔股票的新聞。</p>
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
    <p v-if="error" role="alert" class="mt-2 text-sm text-neutral-500">{{ error }}</p>
  </section>
</template>
