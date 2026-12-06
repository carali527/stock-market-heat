import { defineStore } from 'pinia'
import { ref } from 'vue'
import type { ScreenerQuery } from '@/api/types'
import { cloneQuery } from '@/utils/screenerQuery'

// SPEC §3.3「我的策略」：命名後存在 localStorage，也可以刪除（§9.3 strategies store）
export const STRATEGIES_KEY = 'stock-market-heat:strategies:v1'
export const MAX_NAME_LENGTH = 30

export interface SavedStrategy {
  id: string
  name: string
  query: ScreenerQuery
  createdAt: string
}

function read(): SavedStrategy[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(STRATEGIES_KEY) ?? '[]')
    return Array.isArray(parsed) ? parsed.filter((s) => typeof s?.name === 'string' && s?.query) : []
  } catch {
    return []
  }
}

export const useStrategiesStore = defineStore('strategies', () => {
  const items = ref<SavedStrategy[]>(read())

  function save() {
    localStorage.setItem(STRATEGIES_KEY, JSON.stringify(items.value))
  }

  /** 同名時覆蓋；回傳存好的策略 */
  function add(name: string, query: ScreenerQuery): SavedStrategy {
    const trimmed = name.trim().slice(0, MAX_NAME_LENGTH)
    const strategy: SavedStrategy = {
      id: crypto.randomUUID(),
      name: trimmed,
      query: cloneQuery(query),
      createdAt: new Date().toISOString(),
    }
    items.value = [strategy, ...items.value.filter((s) => s.name !== trimmed)]
    save()
    return strategy
  }

  function remove(id: string) {
    items.value = items.value.filter((s) => s.id !== id)
    save()
  }

  window.addEventListener('storage', (event) => {
    if (event.key === STRATEGIES_KEY) items.value = read()
  })

  return { items, add, remove }
})
