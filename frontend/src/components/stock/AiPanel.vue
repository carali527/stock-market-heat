<script setup lang="ts">
import { Info, MessageCircleQuestion, RotateCw, Sparkles, Square } from 'lucide-vue-next'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { fetchAiQuota } from '@/api/ai'
import { errorMessage, isAbort } from '@/api/client'
import type { AiQuota, AiTemplate, ScreenerQuery } from '@/api/types'
import { postSse } from '@/composables/useSseStream'
import SafeMarkdown from '../SafeMarkdown'
import { formatDate } from '@/utils/format'

// SPEC §3.5 AI 解讀分頁：範本按鈕、串流回答（Markdown）、可以追問一次、一打開就顯示今日剩餘次數。
// 解讀依快照的資料（asOf 那一天的收盤）
const props = defineProps<{ symbol: string; name: string; asOf: string; screen: ScreenerQuery | null }>()

const TEMPLATES: { id: AiTemplate; label: string; hint: string }[] = [
  { id: 'trend', label: '近期走勢', hint: '近 60 日 K 線、均線與 RSI' },
  { id: 'levels', label: '支撐與壓力', hint: '近 120 日高低點與成交量分布' },
  { id: 'why_attention', label: '為何上關注榜', hint: '關注度組成、市場新聞與公告' },
  { id: 'fundamentals', label: '估值與營收', hint: '本益比、殖利率、淨值比、月營收' },
]
const MAX_QUESTION = 200

const quota = ref<AiQuota | null>(null)
const template = ref<AiTemplate | null>(null)
const answer = ref('')
const followQuestion = ref('')
const followAnswer = ref('')
const asked = ref(false) // 已經追問過
const streaming = ref(false)
const cached = ref(false)
const error = ref<string | null>(null)
const done = ref(false)
let controller: AbortController | null = null

const templates = computed(() =>
  props.screen
    ? [...TEMPLATES, { id: 'explain_screen' as const, label: '為何符合篩選條件', hint: '從選股器帶入的條件' }]
    : TEMPLATES,
)
const exhausted = computed(
  () => quota.value != null && (quota.value.remainingToday <= 0 || quota.value.globalRemaining <= 0),
)

async function loadQuota() {
  try {
    quota.value = await fetchAiQuota()
  } catch {
    quota.value = null
  }
}
onMounted(loadQuota)
onBeforeUnmount(() => controller?.abort())

// 每開始或停止一次串流就換一個代號：被取代或停止的串流，之後送來的事件和結束狀態都不寫入畫面
let runId = 0

async function run(body: Record<string, unknown>, target: 'answer' | 'follow') {
  controller?.abort()
  const ctrl = new AbortController()
  controller = ctrl
  const id = ++runId
  const isCurrent = () => id === runId
  streaming.value = true
  error.value = null
  try {
    await postSse(
      '/api/ai/stock',
      body,
      (e) => {
        if (!isCurrent()) return
        const data = e.data as Record<string, unknown>
        if (e.event === 'meta') {
          cached.value = Boolean(data.cached)
          if (quota.value && typeof data.remainingToday === 'number') {
            quota.value = { ...quota.value, remainingToday: data.remainingToday }
          }
        } else if (e.event === 'delta') {
          if (target === 'answer') answer.value += String(data.text ?? '')
          else followAnswer.value += String(data.text ?? '')
        } else if (e.event === 'error') {
          const err = data.error as { message?: unknown } | undefined
          error.value = String(err?.message ?? 'AI 暫時無法回應，請稍後再試')
        } else if (e.event === 'done') {
          if (target === 'answer') done.value = true
        }
      },
      ctrl.signal,
    )
  } catch (err) {
    if (isCurrent() && !isAbort(err)) error.value = errorMessage(err)
  } finally {
    if (isCurrent()) {
      streaming.value = false
      controller = null
    }
    loadQuota() // 失敗時後端可能退回次數
  }
}

function choose(id: AiTemplate) {
  template.value = id
  answer.value = ''
  followAnswer.value = ''
  followQuestion.value = ''
  asked.value = false
  done.value = false
  const body: Record<string, unknown> = { symbol: props.symbol, template: id }
  if (id === 'explain_screen') body.filter = props.screen
  run(body, 'answer')
}

function askFollowUp() {
  const question = followQuestion.value.trim()
  if (!question || !template.value || asked.value) return
  asked.value = true
  followAnswer.value = ''
  const body: Record<string, unknown> = {
    symbol: props.symbol,
    template: template.value,
    followUp: { question, previousAnswer: answer.value },
  }
  if (template.value === 'explain_screen') body.filter = props.screen
  run(body, 'follow')
}

function stop() {
  runId++ // 停止後，這次串流殘留的事件和結束狀態都被忽略
  controller?.abort()
  controller = null
  streaming.value = false
}
</script>

<template>
  <section class="card p-5" aria-labelledby="ai-title">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div class="flex items-center gap-3">
        <span class="grid size-9 place-items-center rounded-lg bg-brand-600 text-white"><Sparkles :size="18" /></span>
        <div>
          <h2 id="ai-title" class="text-lg font-bold">AI 解讀 {{ props.name }}</h2>
          <p class="text-xs text-neutral-500">
            依 {{ formatDate(props.asOf) }} 收盤的資料解讀，只根據本站的資料，不提供買賣建議
          </p>
        </div>
      </div>
      <p
        class="rounded-full bg-brand-50 px-3 py-1 text-xs font-medium text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
        role="status"
      >
        <template v-if="quota">今日剩餘 {{ quota.remainingToday }} 次</template>
        <template v-else>剩餘次數載入中…</template>
      </p>
    </div>

    <p
      v-if="exhausted"
      role="alert"
      class="mt-4 rounded-xl bg-amber-50 px-4 py-3 text-sm text-amber-800 dark:bg-amber-950/40 dark:text-amber-300"
    >
      {{ quota!.globalRemaining <= 0 ? '今日 AI 額度已用完，請明天再試' : '今日 AI 使用次數已達上限，請明天再試' }}
    </p>

    <div class="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3" role="group" aria-label="解讀範本">
      <button
        v-for="t in templates"
        :key="t.id"
        type="button"
        :aria-pressed="template === t.id"
        :disabled="streaming || exhausted"
        class="rounded-xl border px-4 py-3 text-left transition disabled:cursor-not-allowed disabled:opacity-50"
        :class="
          template === t.id
            ? 'border-brand-500 bg-brand-50 dark:bg-brand-700/20'
            : 'border-neutral-200 hover:border-brand-500 dark:border-neutral-700'
        "
        @click="choose(t.id)"
      >
        <span class="block font-semibold">{{ t.label }}</span>
        <span class="mt-0.5 block text-xs text-neutral-500">{{ t.hint }}</span>
      </button>
    </div>

    <div
      v-if="template"
      class="mt-5 rounded-xl border border-neutral-200 p-4 dark:border-neutral-800"
      aria-live="polite"
    >
      <div class="mb-3 flex items-center justify-between gap-2 text-xs text-neutral-500">
        <span
          >{{ templates.find((t) => t.id === template)?.label
          }}<template v-if="cached"> · 今天問過的同一題，不扣次數</template></span
        >
        <button v-if="streaming" type="button" class="flex items-center gap-1 hover:text-neutral-800" @click="stop">
          <Square :size="12" />停止
        </button>
      </div>
      <SafeMarkdown v-if="answer" :source="answer" />
      <p v-else-if="streaming" class="text-sm text-neutral-500">AI 解讀中…</p>

      <div
        v-if="followAnswer || (asked && streaming)"
        class="mt-5 border-t border-neutral-200 pt-4 dark:border-neutral-800"
      >
        <p class="mb-2 text-xs font-semibold text-neutral-500">追問：{{ followQuestion }}</p>
        <SafeMarkdown v-if="followAnswer" :source="followAnswer" />
        <p v-else class="text-sm text-neutral-500">AI 解讀中…</p>
      </div>

      <div v-if="error" role="alert" class="mt-4 flex flex-wrap items-center gap-3 text-sm">
        <span class="font-semibold">{{ error }}</span>
        <button
          v-if="!asked && !exhausted"
          type="button"
          class="inline-flex items-center gap-1 text-brand-600 hover:underline dark:text-brand-100"
          @click="choose(template!)"
        >
          <RotateCw :size="14" />重試
        </button>
      </div>

      <form
        v-if="done && !asked && !streaming"
        class="mt-5 flex flex-col gap-2 sm:flex-row"
        @submit.prevent="askFollowUp"
      >
        <label class="sr-only" for="ai-follow">追問</label>
        <div class="relative flex-1">
          <MessageCircleQuestion
            :size="16"
            class="pointer-events-none absolute top-1/2 left-3 -translate-y-1/2 text-neutral-400"
          />
          <input
            id="ai-follow"
            v-model="followQuestion"
            type="text"
            :maxlength="MAX_QUESTION"
            placeholder="還想知道什麼？可以追問一次"
            class="w-full rounded-xl border border-neutral-200 bg-white py-2.5 pr-14 pl-9 text-sm dark:border-neutral-700 dark:bg-neutral-900"
          />
          <span class="absolute top-1/2 right-3 -translate-y-1/2 text-[11px] text-neutral-400 tabular-nums"
            >{{ followQuestion.length }}/{{ MAX_QUESTION }}</span
          >
        </div>
        <button
          type="submit"
          :disabled="!followQuestion.trim() || exhausted"
          class="rounded-xl bg-brand-600 px-4 py-2.5 text-sm font-semibold text-white disabled:opacity-50"
        >
          追問
        </button>
      </form>

      <p v-if="answer" class="mt-4 flex items-center gap-1 text-xs text-neutral-500">
        <Info :size="13" />以上為 AI 根據資料所做的解讀，僅供參考，不構成任何投資建議。
      </p>
    </div>
  </section>
</template>
