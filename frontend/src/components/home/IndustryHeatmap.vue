<script setup lang="ts">
import { ArrowRight, Flame } from 'lucide-vue-next'
import { computed, ref, watch } from 'vue'
import type { IndustryHeat } from '@/api/types'
import { formatPct, formatPrice, formatRatio, trendClass } from '@/utils/format'
import AsOfNote from '../AsOfNote.vue'
import SectionHeader from '../SectionHeader.vue'

// SPEC §3.2 產業熱度格：顏色代表平均漲跌幅，大小與排序依成交值占比；點選後側欄顯示細節。資料依快照的資料日期
const props = defineProps<{ industries: IndustryHeat[]; date?: string | null; asOf: string }>()
const selectedCode = ref<string | null>(null)
const selected = computed(
  () => props.industries.find((i) => i.code === selectedCode.value) ?? props.industries[0] ?? null,
)
// 切換日期後若原本選的產業不存在，回到成交值最大的產業
watch(
  () => props.industries,
  (list) => {
    if (!list.some((i) => i.code === selectedCode.value)) selectedCode.value = null
  },
)

/** 漲跌幅 → 底色：紅漲綠跌，±5% 以上為最深 */
function tileStyle(pct: number | null) {
  if (pct == null) return { backgroundColor: 'rgb(140 150 148)' }
  const t = Math.min(Math.abs(pct) / 5, 1)
  if (pct === 0) return { backgroundColor: 'rgb(140 150 148)' }
  // 由淺到深內插；淺色端仍保持白字可讀
  const [from, to] =
    pct > 0
      ? [
          [232, 140, 135],
          [196, 43, 46],
        ]
      : [
          [120, 184, 156],
          [14, 112, 76],
        ]
  const mix = from.map((c, i) => Math.round(c + (to[i]! - c) * t))
  return { backgroundColor: `rgb(${mix.join(' ')})` }
}

/** 成交值占比大的產業佔較大的格子 */
function span(share: number | null) {
  if ((share ?? 0) >= 15) return 'col-span-2 row-span-2'
  if ((share ?? 0) >= 4) return 'col-span-2'
  return ''
}

function industryLink(code: string) {
  return props.date ? `/industries/${code}?date=${props.date}` : `/industries/${code}`
}
</script>

<template>
  <section class="card p-5">
    <SectionHeader title="產業熱度" subtitle="顏色代表平均漲跌幅，格子大小依成交值占比" :icon="Flame">
      <AsOfNote :as-of="props.asOf" />
    </SectionHeader>
    <div class="mt-4 grid gap-4 lg:grid-cols-[1fr_17rem]">
      <div class="grid auto-rows-[5.25rem] grid-cols-2 gap-1.5 sm:grid-cols-4 lg:grid-cols-6">
        <button
          v-for="ind in props.industries"
          :key="ind.code"
          type="button"
          class="flex flex-col justify-between overflow-hidden rounded-lg p-2.5 text-left text-white outline-offset-2 transition hover:brightness-105"
          :class="[span(ind.valueShare), selected?.code === ind.code ? 'ring-2 ring-white ring-inset' : '']"
          :style="tileStyle(ind.changePct)"
          :aria-pressed="selected?.code === ind.code"
          @click="selectedCode = ind.code"
        >
          <span class="truncate text-xs font-semibold">{{ ind.name }}</span>
          <span class="text-lg leading-none font-bold tabular-nums">{{ formatPct(ind.changePct) }}</span>
          <span class="truncate text-[10px] tabular-nums opacity-90">
            量能 {{ ind.valueVs5d?.toFixed(1) ?? '—' }}× · {{ ind.valueShare?.toFixed(1) ?? '—' }}%
          </span>
        </button>
      </div>

      <aside
        class="rounded-xl border border-neutral-200 bg-neutral-50 p-4 text-sm dark:border-neutral-800 dark:bg-neutral-900/60"
        aria-live="polite"
      >
        <template v-if="selected">
          <p class="text-xs text-neutral-500">目前產業</p>
          <div class="mt-1 flex items-center justify-between gap-2">
            <h3 class="text-xl font-bold">{{ selected.name }}</h3>
            <span
              class="rounded-md px-2 py-0.5 text-sm font-semibold tabular-nums"
              :class="[trendClass(selected.changePct), (selected.changePct ?? 0) >= 0 ? 'bg-up/10' : 'bg-down/10']"
              >{{ formatPct(selected.changePct) }}</span
            >
          </div>
          <dl class="mt-3 grid grid-cols-2 gap-y-2 text-xs">
            <div>
              <dt class="text-neutral-500">成交值占比</dt>
              <dd class="text-base font-semibold tabular-nums">{{ selected.valueShare?.toFixed(1) ?? '—' }}%</dd>
            </div>
            <div>
              <dt class="text-neutral-500">上漲家數</dt>
              <dd class="text-base font-semibold tabular-nums">
                {{ selected.upRatio == null ? '—' : `${(selected.upRatio * 100).toFixed(0)}%` }}
              </dd>
            </div>
            <div>
              <dt class="text-neutral-500">成交值比 5 日均</dt>
              <dd class="font-semibold tabular-nums">{{ formatRatio(selected.valueVs5d) }}</dd>
            </div>
            <div>
              <dt class="text-neutral-500">成交值加權漲跌</dt>
              <dd class="font-semibold tabular-nums" :class="trendClass(selected.changePctValueWeighted)">
                {{ formatPct(selected.changePctValueWeighted) }}
              </dd>
            </div>
          </dl>
          <p class="mt-4 border-t border-neutral-200 pt-3 text-xs text-neutral-500 dark:border-neutral-800">
            漲幅前 3 檔
          </p>
          <ul class="mt-1 divide-y divide-neutral-200 dark:divide-neutral-800">
            <li v-for="s in selected.topStocks" :key="s.symbol" class="flex items-center justify-between py-2">
              <RouterLink :to="`/stocks/${s.symbol}`" class="font-semibold hover:underline">
                {{ s.name }} <span class="text-xs font-normal text-neutral-500">{{ s.symbol }}</span>
              </RouterLink>
              <span class="text-right text-xs tabular-nums">
                <span class="text-neutral-500">{{ formatPrice(s.close) }}</span>
                <span class="ml-2 font-semibold" :class="trendClass(s.changePct)">{{ formatPct(s.changePct) }}</span>
              </span>
            </li>
          </ul>
          <RouterLink
            :to="industryLink(selected.code)"
            class="mt-3 flex items-center justify-center gap-1 border-t border-neutral-200 pt-3 text-sm font-semibold text-brand-600 hover:underline dark:border-neutral-800 dark:text-brand-100"
          >
            查看產業全部個股<ArrowRight :size="15" />
          </RouterLink>
        </template>
        <p v-else class="text-xs text-neutral-500">沒有產業資料。</p>
      </aside>
    </div>
  </section>
</template>
