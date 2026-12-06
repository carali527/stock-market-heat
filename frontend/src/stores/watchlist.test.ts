import { createPinia, setActivePinia } from 'pinia'
import { beforeEach, describe, expect, it } from 'vitest'
import { WATCHLIST_KEY, useWatchlistStore } from './watchlist'

beforeEach(() => {
  localStorage.clear()
  setActivePinia(createPinia())
})

describe('watchlist store', () => {
  it('stores newest first in the SPEC §3.4 format', () => {
    const store = useWatchlistStore()
    store.toggle('2330')
    store.toggle('0050')
    const saved = JSON.parse(localStorage.getItem(WATCHLIST_KEY)!)
    expect(saved.map((i: { symbol: string }) => i.symbol)).toEqual(['0050', '2330'])
    expect(Date.parse(saved[0].addedAt)).not.toBeNaN()
    store.toggle('2330')
    expect(store.has('2330')).toBe(false)
  })

  it('syncs from other tabs via the storage event', () => {
    const store = useWatchlistStore()
    const value = JSON.stringify([{ symbol: '2454', addedAt: '2026-11-30T00:00:00.000Z' }])
    localStorage.setItem(WATCHLIST_KEY, value)
    window.dispatchEvent(new StorageEvent('storage', { key: WATCHLIST_KEY, newValue: value }))
    expect(store.has('2454')).toBe(true)
  })

  it('ignores corrupted storage', () => {
    localStorage.setItem(WATCHLIST_KEY, '{bad')
    expect(useWatchlistStore().items).toEqual([])
  })
})
