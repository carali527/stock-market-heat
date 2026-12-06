import { defineStore } from 'pinia'
import { ref, shallowRef } from 'vue'
import { errorMessage } from '@/api/client'
import { fetchDates, fetchOverview, fetchStockList } from '@/api/market'
import type { MarketDates, Overview, StockListItem } from '@/api/types'

// SPEC §9.3：overview（含 marketStatus）和股票清單
export const useMarketStore = defineStore('market', () => {
  const overview = shallowRef<Overview | null>(null)
  /** 最新一天的 overview，給每一頁的市場行情列使用；檢視歷史日期時不被覆蓋 */
  const latest = shallowRef<Overview | null>(null)
  const loading = ref(false)
  const error = ref<string | null>(null)
  const dates = shallowRef<MarketDates | null>(null)
  const stocks = shallowRef<StockListItem[]>([])
  const stocksError = ref<string | null>(null)

  // 行情列和首頁都要最新一天：共用進行中的請求，剛載入過就直接沿用（SPEC §11.2：首頁只發一個主要請求）
  const LATEST_FRESH_MS = 5 * 60 * 1000
  let latestInflight: Promise<Overview> | null = null
  let latestLoadedAt = 0
  let stocksPromise: Promise<void> | null = null
  let seq = 0

  function requestLatest(): Promise<Overview> {
    if (latest.value && Date.now() - latestLoadedAt < LATEST_FRESH_MS) return Promise.resolve(latest.value)
    latestInflight ??= fetchOverview(null)
      .then((data) => {
        latestLoadedAt = Date.now()
        return data
      })
      .finally(() => {
        latestInflight = null
      })
    return latestInflight
  }

  async function loadOverview(date?: string | null) {
    const token = ++seq
    loading.value = true
    error.value = null
    try {
      const data = date ? await fetchOverview(date) : await requestLatest()
      if (data.isLatest) latest.value = data
      if (token !== seq) return // 已經切到別的日期
      overview.value = data
    } catch (err) {
      if (token === seq) error.value = errorMessage(err)
    } finally {
      if (token === seq) loading.value = false
    }
  }

  /** 行情列需要最新一天的資料；已經有或正在載入時不重複請求 */
  async function ensureLatest() {
    try {
      latest.value = await requestLatest()
    } catch {
      // 行情列只顯示「行情載入中」；主要錯誤由各頁面呈現
    }
  }

  async function loadDates() {
    if (dates.value) return
    try {
      dates.value = await fetchDates()
    } catch {
      dates.value = null
    }
  }

  function loadStocks(): Promise<void> {
    stocksPromise ??= fetchStockList()
      .then((list) => {
        stocks.value = list
        stocksError.value = null
      })
      .catch((err) => {
        stocksError.value = errorMessage(err)
        stocksPromise = null
      })
    return stocksPromise
  }

  return {
    overview,
    latest,
    loading,
    error,
    dates,
    stocks,
    stocksError,
    loadOverview,
    ensureLatest,
    loadDates,
    loadStocks,
  }
})
