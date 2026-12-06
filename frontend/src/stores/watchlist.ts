import { defineStore } from 'pinia'
import { computed, ref } from 'vue'

// SPEC §3.4：localStorage key 與格式；最新加入的在最前面；用 storage 事件跨分頁同步
export const WATCHLIST_KEY = 'stock-market-heat:watchlist:v1'

export interface WatchItem {
  symbol: string
  addedAt: string
  note?: string
}

function read(): WatchItem[] {
  try {
    const parsed = JSON.parse(localStorage.getItem(WATCHLIST_KEY) ?? '[]')
    return Array.isArray(parsed) ? parsed.filter((i) => typeof i?.symbol === 'string') : []
  } catch {
    return []
  }
}

export const useWatchlistStore = defineStore('watchlist', () => {
  const items = ref<WatchItem[]>(read())
  const symbols = computed(() => new Set(items.value.map((i) => i.symbol)))

  function save() {
    localStorage.setItem(WATCHLIST_KEY, JSON.stringify(items.value))
  }

  function has(symbol: string) {
    return symbols.value.has(symbol)
  }

  function toggle(symbol: string) {
    if (has(symbol)) {
      items.value = items.value.filter((i) => i.symbol !== symbol)
    } else {
      items.value = [{ symbol, addedAt: new Date().toISOString() }, ...items.value]
    }
    save()
  }

  function add(symbol: string) {
    if (!has(symbol)) toggle(symbol)
  }

  function remove(symbol: string) {
    if (has(symbol)) toggle(symbol)
  }

  /** 備註最多 100 字；空字串視為刪除備註 */
  function setNote(symbol: string, note: string) {
    const trimmed = note.trim().slice(0, 100)
    items.value = items.value.map((i) => {
      if (i.symbol !== symbol) return i
      const next: WatchItem = { symbol: i.symbol, addedAt: i.addedAt }
      if (trimmed) next.note = trimmed
      return next
    })
    save()
  }

  window.addEventListener('storage', (event) => {
    if (event.key === WATCHLIST_KEY) items.value = read()
  })

  return { items, has, toggle, add, remove, setNote }
})
