<script setup lang="ts">
import { Compass } from 'lucide-vue-next'
import { onBeforeUnmount, onMounted } from 'vue'
import StockSearch from '@/components/StockSearch.vue'

// 找不到頁面：給使用者回首頁或直接搜尋股票；不讓搜尋引擎收錄
let robots: HTMLMetaElement | null = null
onMounted(() => {
  document.title = '找不到頁面｜stock-market-heat'
  robots = document.createElement('meta')
  robots.name = 'robots'
  robots.content = 'noindex'
  document.head.appendChild(robots)
})
onBeforeUnmount(() => robots?.remove())
</script>

<template>
  <main class="mx-auto w-full max-w-xl px-4 py-16 text-center">
    <Compass :size="36" class="mx-auto text-brand-600 dark:text-brand-100" />
    <h1 class="mt-4 text-2xl font-bold">找不到這個頁面</h1>
    <p class="mt-2 text-sm text-neutral-500">網址可能打錯了，或這個頁面已經不存在。可以直接搜尋股票：</p>
    <div class="mx-auto mt-6 flex justify-center"><StockSearch /></div>
    <div class="mt-6 flex justify-center gap-3 text-sm">
      <RouterLink to="/" class="rounded-xl bg-brand-600 px-4 py-2 font-semibold text-white hover:bg-brand-700"
        >回到市場熱度</RouterLink
      >
      <RouterLink
        to="/screener"
        class="rounded-xl border border-neutral-200 px-4 py-2 font-semibold hover:bg-neutral-50 dark:border-neutral-700 dark:hover:bg-neutral-800"
        >打開選股器</RouterLink
      >
    </div>
  </main>
</template>
