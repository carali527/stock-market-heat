<script setup lang="ts">
import { Sparkles } from 'lucide-vue-next'
import { ref } from 'vue'
import { textToFilter } from '@/api/ai'
import { errorMessage } from '@/api/client'
import type { ScreenerQuery } from '@/api/types'

// M7（SPEC §8.4）：用一句話描述想找的股票，AI 轉成篩選條件後直接套用
const emit = defineEmits<{ apply: [filter: ScreenerQuery, explanation: string] }>()
const MAX = 200

const text = ref('')
const loading = ref(false)
const error = ref<string | null>(null)
const remaining = ref<number | null>(null)

async function submit() {
  const value = text.value.trim()
  if (!value || loading.value) return
  loading.value = true
  error.value = null
  try {
    const res = await textToFilter(value)
    remaining.value = res.remainingToday
    emit('apply', res.filter, res.explanation)
  } catch (err) {
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}
</script>

<template>
  <form class="card flex flex-col gap-2 p-4" aria-label="用一句話描述想找的股票" @submit.prevent="submit">
    <div class="flex flex-col gap-2 sm:flex-row">
      <label class="relative flex-1">
        <span class="sr-only">用一句話描述想找的股票</span>
        <Sparkles
          :size="16"
          class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-brand-600 dark:text-brand-100"
        />
        <input
          v-model="text"
          type="text"
          :maxlength="MAX"
          placeholder="用一句話描述想找的股票，例如：最近爆量突破季線的半導體股"
          class="w-full rounded-xl border border-neutral-200 bg-white py-2.5 pr-3 pl-9 text-sm dark:border-neutral-700 dark:bg-neutral-900"
        />
      </label>
      <button
        type="submit"
        :disabled="!text.trim() || loading"
        class="rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold whitespace-nowrap text-white disabled:opacity-50"
      >
        {{ loading ? 'AI 轉換中…' : 'AI 轉成條件' }}
      </button>
    </div>
    <p class="text-xs text-neutral-500">
      每次轉換使用 1 次 AI 額度<template v-if="remaining != null">，今日剩餘 {{ remaining }} 次</template
      >。轉出的條件會套用到下方，可以再手動調整。
    </p>
    <p v-if="error" role="alert" class="text-sm font-semibold text-up">{{ error }}</p>
  </form>
</template>
