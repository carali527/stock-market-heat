<script setup lang="ts">
import { Bookmark, LayoutGrid, Moon, SlidersHorizontal, Sun, TrendingUp } from 'lucide-vue-next'
import { useTheme } from '@/composables/useTheme'
import StockSearch from './StockSearch.vue'

const links = [
  { to: '/', label: '市場熱度', icon: LayoutGrid },
  { to: '/screener', label: '選股器', icon: SlidersHorizontal },
  { to: '/watchlist', label: '自選股', icon: Bookmark },
]
const { isDark, toggle } = useTheme()
</script>

<template>
  <header class="border-b border-neutral-200 bg-white dark:border-neutral-800 dark:bg-neutral-950">
    <div class="mx-auto flex max-w-6xl flex-wrap items-center gap-x-4 gap-y-2 px-4 py-3">
      <RouterLink
        to="/"
        aria-label="市場熱度首頁"
        class="grid size-9 place-items-center rounded-lg bg-brand-600 text-white shadow-sm"
      >
        <TrendingUp :size="20" :stroke-width="2.5" />
      </RouterLink>
      <nav class="flex gap-1 text-sm">
        <RouterLink
          v-for="link in links"
          :key="link.to"
          :to="link.to"
          class="flex items-center gap-1.5 rounded-lg px-3 py-2 text-neutral-600 hover:bg-neutral-100 dark:text-neutral-400 dark:hover:bg-neutral-800"
          exact-active-class="!bg-brand-50 font-semibold !text-brand-700 dark:!bg-brand-700/25 dark:!text-brand-100"
        >
          <component :is="link.icon" :size="16" />
          <span class="hidden sm:inline">{{ link.label }}</span>
          <span class="sm:hidden">{{ link.label.slice(0, 2) }}</span>
        </RouterLink>
      </nav>
      <div class="ml-auto flex w-full items-center gap-2 sm:w-auto">
        <StockSearch />
        <button
          type="button"
          :aria-label="isDark ? '切換為淺色模式' : '切換為深色模式'"
          :title="isDark ? '切換為淺色模式' : '切換為深色模式'"
          class="grid size-9 shrink-0 place-items-center rounded-lg text-neutral-600 hover:bg-neutral-100 dark:text-neutral-300 dark:hover:bg-neutral-800"
          @click="toggle"
        >
          <Sun v-if="isDark" :size="18" />
          <Moon v-else :size="18" />
        </button>
      </div>
    </div>
  </header>
</template>
