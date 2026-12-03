<script setup lang="ts">
import AppFooter from '@/components/AppFooter.vue'
import AppHeader from '@/components/AppHeader.vue'
import MarketBar from '@/components/MarketBar.vue'
</script>

<template>
  <div class="flex min-h-screen flex-col bg-canvas text-neutral-900 dark:bg-neutral-950 dark:text-neutral-100">
    <AppHeader />
    <MarketBar />
    <RouterView class="flex-1" />
    <AppFooter />
  </div>
</template>
