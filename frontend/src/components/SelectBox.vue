<script setup lang="ts">
import { ChevronDown } from 'lucide-vue-next'

// 統一外觀的下拉選單：隱藏原生箭頭，改用自己的箭頭並留出右側空間，避免箭頭貼著邊框或蓋住文字
defineOptions({ inheritAttrs: false })
const model = defineModel<string>({ required: true })
defineProps<{ options: { value: string; label: string }[]; label: string }>()
</script>

<template>
  <div class="relative min-w-0" :class="$attrs.class">
    <select
      v-model="model"
      :aria-label="label"
      class="w-full appearance-none truncate rounded-xl border border-neutral-200 bg-white py-2 pr-8 pl-3 text-sm outline-none focus:border-brand-500 dark:border-neutral-700 dark:bg-neutral-900"
    >
      <option v-for="o in options" :key="o.value" :value="o.value">{{ o.label }}</option>
    </select>
    <ChevronDown
      :size="16"
      class="pointer-events-none absolute top-1/2 right-2.5 -translate-y-1/2 text-neutral-400"
      aria-hidden="true"
    />
  </div>
</template>
