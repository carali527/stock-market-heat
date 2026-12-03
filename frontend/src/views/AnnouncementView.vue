<script setup lang="ts">
import { ArrowLeft, RotateCw } from 'lucide-vue-next'
import { computed, onBeforeUnmount, ref, shallowRef, watch } from 'vue'
import { useRoute } from 'vue-router'
import { errorMessage } from '@/api/client'
import { fetchAnnouncement } from '@/api/stocks'
import type { AnnouncementDetail } from '@/api/types'
import { formatDate } from '@/utils/format'

// SPEC §8.0「連結與 SEO」：站內公告頁，有自己的 title、description、canonical；
// 底部註明資料來源並連到觀測站首頁
const route = useRoute()
const symbol = computed(() => String(route.params.symbol).toUpperCase())
const id = computed(() => String(route.params.id))

const data = shallowRef<AnnouncementDetail | null>(null)
const error = ref<string | null>(null)
const loading = ref(false)

function setMeta(name: string, content: string) {
  let el = document.head.querySelector<HTMLMetaElement>(`meta[name="${name}"]`)
  if (!el) {
    el = document.createElement('meta')
    el.name = name
    document.head.appendChild(el)
  }
  el.content = content
}

function setCanonical(href: string | null) {
  let el = document.head.querySelector<HTMLLinkElement>('link[rel="canonical"]')
  if (!href) {
    el?.remove()
    return
  }
  if (!el) {
    el = document.createElement('link')
    el.rel = 'canonical'
    document.head.appendChild(el)
  }
  el.href = href
}

async function load() {
  loading.value = true
  error.value = null
  try {
    const a = await fetchAnnouncement(symbol.value, id.value)
    data.value = a
    document.title = `${a.name} ${a.symbol} 重大訊息：${a.subject}｜stock-market-heat`
    setMeta('description', a.description.replace(/\s+/g, ' ').slice(0, 120))
    setCanonical(`${window.location.origin}${a.path}`)
  } catch (err) {
    data.value = null
    error.value = errorMessage(err)
  } finally {
    loading.value = false
  }
}

watch([symbol, id], load, { immediate: true })
onBeforeUnmount(() => setCanonical(null))
</script>

<template>
  <main class="mx-auto w-full max-w-3xl px-4 py-6">
    <RouterLink
      :to="`/stocks/${symbol}`"
      class="inline-flex items-center gap-1.5 text-sm text-neutral-500 hover:underline"
    >
      <ArrowLeft :size="15" />返回個股頁
    </RouterLink>

    <div v-if="error" role="alert" class="card mt-6 px-4 py-10 text-center">
      <p class="font-semibold">{{ error }}</p>
      <button
        type="button"
        class="mt-4 inline-flex items-center gap-1.5 rounded-lg bg-brand-600 px-4 py-2 text-sm font-semibold text-white"
        @click="load"
      >
        <RotateCw :size="15" />重新載入
      </button>
    </div>
    <div v-else-if="loading && !data" class="card mt-6 h-64 animate-pulse" aria-busy="true" />

    <article v-else-if="data" class="card mt-6 p-6">
      <p class="text-sm text-neutral-500">
        <RouterLink
          :to="`/stocks/${data.symbol}`"
          class="font-semibold text-neutral-800 hover:underline dark:text-neutral-200"
          >{{ data.name }} {{ data.symbol }}</RouterLink
        >
        · 重大訊息
      </p>
      <h1 class="mt-2 text-2xl leading-snug font-bold">{{ data.subject }}</h1>
      <dl class="mt-4 grid grid-cols-2 gap-3 text-sm sm:grid-cols-3">
        <div>
          <dt class="text-xs text-neutral-500">發言時間</dt>
          <dd class="font-medium tabular-nums">{{ formatDate(data.date) }} {{ data.time }}</dd>
        </div>
        <div v-if="data.occurredDate">
          <dt class="text-xs text-neutral-500">事實發生日</dt>
          <dd class="font-medium tabular-nums">{{ formatDate(data.occurredDate) }}</dd>
        </div>
        <div v-if="data.clause">
          <dt class="text-xs text-neutral-500">符合條款</dt>
          <dd class="font-medium">{{ data.clause }}</dd>
        </div>
      </dl>
      <h2 class="mt-6 text-sm font-semibold text-neutral-500">說明</h2>
      <p class="mt-2 leading-relaxed whitespace-pre-line">{{ data.description }}</p>
      <p class="mt-8 border-t border-neutral-200 pt-4 text-xs text-neutral-500 dark:border-neutral-800">
        資料來源：<a
          href="https://mops.twse.com.tw/"
          target="_blank"
          rel="noopener noreferrer nofollow"
          class="underline"
          >公開資訊觀測站</a
        >
      </p>
    </article>
  </main>
</template>
