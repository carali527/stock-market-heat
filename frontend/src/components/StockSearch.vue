<script setup lang="ts">
import { Search } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import { useRouter } from 'vue-router'
import { useMarketStore } from '@/stores/market'
import { searchStocks } from '@/utils/search'

// SPEC §3.1：輸入代碼或名稱，Enter 進入個股頁；ETF 也搜尋得到
// pick 模式（自選股的「加入股票」）：選了之後回傳代碼，不跳頁
const props = withDefaults(defineProps<{ pick?: boolean; placeholder?: string; autofocus?: boolean }>(), {
  pick: false,
  placeholder: '搜尋代碼或名稱',
  autofocus: false,
})
const emit = defineEmits<{ pick: [symbol: string] }>()
const market = useMarketStore()
const router = useRouter()
const query = ref('')
const open = ref(false)
const active = ref(0)

const results = computed(() => searchStocks(market.stocks, query.value))

function onFocus() {
  open.value = true
  market.loadStocks()
}

function go(symbol: string) {
  query.value = ''
  open.value = false
  if (props.pick) emit('pick', symbol)
  else router.push(`/stocks/${symbol}`)
}

function onEnter() {
  const pick = results.value[active.value] ?? results.value[0]
  if (pick) go(pick.symbol)
}

function move(step: number) {
  const n = results.value.length
  if (n) active.value = (active.value + step + n) % n
}
</script>

<template>
  <div class="relative w-full sm:w-72">
    <Search :size="16" class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-neutral-400" />
    <input
      v-model="query"
      type="search"
      :placeholder="props.placeholder"
      :autofocus="props.autofocus"
      aria-label="搜尋股票"
      class="w-full rounded-xl border border-neutral-200 bg-neutral-50 py-2 pr-3 pl-9 text-sm outline-none focus:border-brand-500 focus:bg-white dark:border-neutral-700 dark:bg-neutral-900 dark:focus:bg-neutral-900"
      @focus="onFocus"
      @blur="open = false"
      @input="active = 0"
      @keydown.enter.prevent="onEnter"
      @keydown.down.prevent="move(1)"
      @keydown.up.prevent="move(-1)"
      @keydown.esc="open = false"
    />
    <ul
      v-if="open && query.trim()"
      role="listbox"
      class="absolute right-0 left-0 z-20 mt-1 overflow-hidden rounded-xl border border-neutral-200 bg-white shadow-lg dark:border-neutral-700 dark:bg-neutral-900"
    >
      <li v-if="market.stocksError" class="px-3 py-2 text-sm text-neutral-500">{{ market.stocksError }}</li>
      <li v-else-if="!results.length" class="px-3 py-2 text-sm text-neutral-500">找不到符合的股票</li>
      <li
        v-for="(item, i) in results"
        :key="item.symbol"
        role="option"
        :aria-selected="i === active"
        class="flex cursor-pointer items-center justify-between px-3 py-2 text-sm"
        :class="i === active ? 'bg-neutral-100 dark:bg-neutral-800' : ''"
        @mousedown.prevent="go(item.symbol)"
        @mouseenter="active = i"
      >
        <span>
          <span class="font-medium">{{ item.name }}</span>
          <span class="ml-2 text-neutral-500">{{ item.symbol }}</span>
        </span>
        <span class="text-xs text-neutral-500">{{ item.isEtf ? 'ETF' : item.industryName }}</span>
      </li>
    </ul>
  </div>
</template>
