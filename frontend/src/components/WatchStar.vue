<script setup lang="ts">
import { Star } from 'lucide-vue-next'
import { computed } from 'vue'
import { useWatchlistStore } from '@/stores/watchlist'

const props = defineProps<{ symbol: string; name?: string }>()
const watchlist = useWatchlistStore()
const on = computed(() => watchlist.has(props.symbol))
const label = computed(() => `${on.value ? '移除自選' : '加入自選'} ${props.name ?? props.symbol}`)
</script>

<template>
  <button
    type="button"
    :aria-label="label"
    :aria-pressed="on"
    :title="label"
    class="grid size-7 place-items-center rounded-md hover:bg-neutral-100 dark:hover:bg-neutral-800"
    @click.stop.prevent="watchlist.toggle(symbol)"
  >
    <Star
      :size="17"
      :class="
        on
          ? 'fill-amber-400 text-amber-400'
          : 'fill-neutral-200 text-neutral-200 dark:fill-neutral-700 dark:text-neutral-700'
      "
    />
  </button>
</template>
