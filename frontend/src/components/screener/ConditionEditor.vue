<script setup lang="ts">
import { ChevronDown, Plus, Search, SlidersHorizontal, X } from 'lucide-vue-next'
import { computed, ref } from 'vue'
import type { Market, ScreenerCondition, ScreenerField, ScreenerQuery } from '@/api/types'
import SelectBox from '../SelectBox.vue'

// SPEC §3.3 條件編輯器：市場、產業（多選）、包含 ETF、條件組合（AND，最多 10 個）
const props = defineProps<{
  fields: ScreenerField[]
  industries: { code: string; name: string }[]
}>()
const query = defineModel<ScreenerQuery>({ required: true })
const emit = defineEmits<{ apply: []; save: [name: string]; clear: [] }>()

const MAX_CONDITIONS = 10
const OP_LABELS: Record<string, string> = { '>': '>', '>=': '≥', '<': '<', '<=': '≤', '==': '=', '!=': '≠' }
const byField = computed(() => new Map(props.fields.map((f) => [f.field, f])))
const fieldOptions = computed(() => props.fields.map((f) => ({ value: f.field, label: f.label })))
const BOOL_OPTIONS = [
  { value: 'true', label: '是' },
  { value: 'false', label: '否' },
]

function toggleMarket(m: Market, on: boolean) {
  const set = new Set(query.value.market)
  if (on) set.add(m)
  else set.delete(m)
  query.value.market = (['TSE', 'OTC'] as Market[]).filter((x) => set.has(x))
}

function toggleIndustry(code: string, on: boolean) {
  const set = new Set(query.value.industry)
  if (on) set.add(code)
  else set.delete(code)
  query.value.industry = [...set]
}

const industryLabel = computed(() => {
  const picked = query.value.industry
  if (!picked.length) return '全部產業'
  const names = props.industries.filter((i) => picked.includes(i.code)).map((i) => i.name)
  return names.length <= 2 ? names.join('、') : `${names.slice(0, 2).join('、')} 等 ${names.length} 個`
})

function defaultCondition(field: ScreenerField): ScreenerCondition {
  return field.type === 'boolean'
    ? { field: field.field, op: '==', value: true }
    : { field: field.field, op: '>=', value: 0 }
}

function addCondition() {
  const first = props.fields.find((f) => !query.value.conditions.some((c) => c.field === f.field)) ?? props.fields[0]
  if (first && query.value.conditions.length < MAX_CONDITIONS) query.value.conditions.push(defaultCondition(first))
}

function changeField(index: number, field: string) {
  const f = byField.value.get(field)
  if (f) query.value.conditions[index] = defaultCondition(f)
}

function changeValue(index: number, raw: string) {
  const c = query.value.conditions[index]!
  if (byField.value.get(c.field)?.type === 'boolean') c.value = raw === 'true'
  else c.value = raw === '' ? 0 : Number(raw)
}

const naming = ref(false)
const name = ref('')
function confirmSave() {
  if (!name.value.trim()) return
  emit('save', name.value)
  naming.value = false
  name.value = ''
}

// SPEC §4.3：窄螢幕上條件編輯器可以收合
const collapsed = ref(false)
</script>

<template>
  <section class="card p-5" aria-labelledby="editor-title">
    <div class="flex items-center justify-between gap-2">
      <h2 id="editor-title" class="flex items-center gap-2 text-lg font-bold">
        <SlidersHorizontal :size="20" class="text-brand-600 dark:text-brand-100" />篩選條件
      </h2>
      <div class="flex items-center gap-3">
        <button type="button" class="text-xs text-neutral-500 hover:underline" @click="emit('clear')">清除全部</button>
        <button
          type="button"
          class="rounded-lg p-1 text-neutral-500 lg:hidden"
          :aria-expanded="!collapsed"
          :aria-label="collapsed ? '展開篩選條件' : '收合篩選條件'"
          @click="collapsed = !collapsed"
        >
          <ChevronDown :size="18" :class="collapsed ? '' : 'rotate-180'" />
        </button>
      </div>
    </div>

    <div :class="collapsed ? 'hidden lg:block' : ''">
      <fieldset class="mt-4">
        <legend class="text-sm font-semibold">市場</legend>
        <div class="mt-2 grid grid-cols-2 gap-2">
          <label
            v-for="m in [
              { key: 'TSE', label: '上市' },
              { key: 'OTC', label: '上櫃' },
            ] as const"
            :key="m.key"
            class="flex cursor-pointer items-center gap-2 rounded-xl border border-neutral-200 px-3 py-2.5 text-sm dark:border-neutral-700"
          >
            <input
              type="checkbox"
              class="size-4 accent-brand-600"
              :checked="query.market.includes(m.key)"
              @change="toggleMarket(m.key, ($event.target as HTMLInputElement).checked)"
            />
            {{ m.label }}
          </label>
        </div>
      </fieldset>

      <div class="mt-4">
        <p class="text-sm font-semibold">產業</p>
        <details class="group relative mt-2">
          <summary
            class="flex cursor-pointer list-none items-center justify-between rounded-xl border border-neutral-200 px-3 py-2.5 text-sm dark:border-neutral-700"
          >
            <span class="truncate">{{ industryLabel }}</span>
            <ChevronDown :size="16" class="text-neutral-400 group-open:rotate-180" />
          </summary>
          <div
            class="absolute z-20 mt-1 max-h-64 w-full overflow-y-auto rounded-xl border border-neutral-200 bg-white p-2 shadow-lg dark:border-neutral-700 dark:bg-neutral-900"
          >
            <label
              v-for="ind in props.industries"
              :key="ind.code"
              class="flex cursor-pointer items-center gap-2 rounded-lg px-2 py-1.5 text-sm hover:bg-neutral-50 dark:hover:bg-neutral-800"
            >
              <input
                type="checkbox"
                class="size-4 accent-brand-600"
                :checked="query.industry.includes(ind.code)"
                @change="toggleIndustry(ind.code, ($event.target as HTMLInputElement).checked)"
              />
              {{ ind.name }}
            </label>
          </div>
        </details>
      </div>

      <label class="mt-4 flex cursor-pointer items-center justify-between text-sm">
        <span class="font-semibold">包含 ETF</span>
        <input v-model="query.includeEtf" type="checkbox" role="switch" class="peer sr-only" />
        <span
          class="relative h-6 w-11 rounded-full bg-neutral-300 transition peer-checked:bg-brand-600 peer-focus-visible:ring-2 peer-focus-visible:ring-brand-500 after:absolute after:top-0.5 after:left-0.5 after:size-5 after:rounded-full after:bg-white after:transition peer-checked:after:translate-x-5 dark:bg-neutral-700"
          aria-hidden="true"
        />
      </label>

      <div class="mt-5 border-t border-neutral-200 pt-4 dark:border-neutral-800">
        <div class="flex items-baseline justify-between">
          <p class="text-sm font-semibold">條件組合</p>
          <p class="text-xs text-neutral-500">需同時符合全部條件</p>
        </div>
        <p v-if="!query.conditions.length" class="mt-3 text-sm text-neutral-500">
          還沒有條件，會列出全部股票（依排序取前 200 筆）。
        </p>
        <ol class="mt-3 space-y-2.5">
          <li
            v-for="(c, i) in query.conditions"
            :key="i"
            class="rounded-xl border border-neutral-200 bg-neutral-50/60 p-2.5 dark:border-neutral-800 dark:bg-neutral-900/40"
          >
            <!-- 第一行：欄位名稱佔滿整行，長名稱（例如「突破季線（MA60）」）不會被截斷 -->
            <div class="flex items-center gap-2">
              <span
                class="grid size-6 shrink-0 place-items-center rounded-full bg-brand-50 text-xs font-semibold text-brand-700 dark:bg-brand-700/25 dark:text-brand-100"
                >{{ i + 1 }}</span
              >
              <SelectBox
                class="flex-1"
                :model-value="c.field"
                :options="fieldOptions"
                :label="`第 ${i + 1} 個條件的欄位`"
                @update:model-value="changeField(i, $event)"
              />
              <button
                type="button"
                :aria-label="`移除第 ${i + 1} 個條件`"
                class="grid size-7 shrink-0 place-items-center rounded-md text-neutral-400 hover:bg-neutral-100 hover:text-neutral-700 dark:hover:bg-neutral-800 dark:hover:text-neutral-200"
                @click="query.conditions.splice(i, 1)"
              >
                <X :size="16" />
              </button>
            </div>
            <!-- 第二行：運算子、值、單位，和欄位對齊 -->
            <div class="mt-2 flex items-center gap-2 pr-9 pl-8">
              <SelectBox
                v-model="c.op"
                class="w-20 shrink-0"
                :options="(byField.get(c.field)?.ops ?? []).map((op) => ({ value: op, label: OP_LABELS[op] ?? op }))"
                :label="`第 ${i + 1} 個條件的運算子`"
              />
              <SelectBox
                v-if="byField.get(c.field)?.type === 'boolean'"
                class="flex-1"
                :model-value="String(c.value)"
                :options="BOOL_OPTIONS"
                :label="`第 ${i + 1} 個條件的值`"
                @update:model-value="changeValue(i, $event)"
              />
              <template v-else>
                <input
                  :value="c.value"
                  type="number"
                  step="any"
                  inputmode="decimal"
                  :aria-label="`第 ${i + 1} 個條件的值`"
                  class="min-w-0 flex-1 rounded-xl border border-neutral-200 bg-white px-3 py-2 text-sm tabular-nums outline-none focus:border-brand-500 dark:border-neutral-700 dark:bg-neutral-900"
                  @input="changeValue(i, ($event.target as HTMLInputElement).value)"
                />
                <span v-if="byField.get(c.field)?.unit" class="shrink-0 text-xs text-neutral-500">{{
                  byField.get(c.field)?.unit
                }}</span>
              </template>
            </div>
          </li>
        </ol>
        <button
          v-if="query.conditions.length < MAX_CONDITIONS"
          type="button"
          class="mt-3 flex items-center gap-1 text-sm font-semibold text-brand-600 dark:text-brand-100"
          @click="addCondition"
        >
          <Plus :size="16" />新增條件
        </button>
      </div>

      <button
        type="button"
        class="mt-5 flex w-full items-center justify-center gap-2 rounded-xl bg-brand-600 py-3 font-semibold text-white hover:bg-brand-700 disabled:opacity-50"
        :disabled="!query.market.length"
        @click="emit('apply')"
      >
        <Search :size="18" />開始篩選
      </button>
      <p v-if="!query.market.length" class="mt-2 text-xs text-up">請至少選擇一個市場</p>

      <form v-if="naming" class="mt-2 flex gap-2" @submit.prevent="confirmSave">
        <input
          v-model="name"
          type="text"
          maxlength="30"
          placeholder="策略名稱"
          aria-label="策略名稱"
          class="min-w-0 flex-1 rounded-xl border border-neutral-200 bg-white px-3 py-2 text-sm dark:border-neutral-700 dark:bg-neutral-900"
        />
        <button type="submit" class="rounded-xl bg-brand-600 px-4 text-sm font-semibold text-white">儲存</button>
        <button type="button" class="text-sm text-neutral-500" @click="naming = false">取消</button>
      </form>
      <button
        v-else
        type="button"
        class="mt-2 w-full rounded-xl border border-neutral-200 py-2.5 text-sm text-neutral-700 hover:bg-neutral-50 dark:border-neutral-700 dark:text-neutral-300 dark:hover:bg-neutral-800"
        @click="naming = true"
      >
        儲存這組策略
      </button>
    </div>
  </section>
</template>
