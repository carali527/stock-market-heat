// 給頁面使用的即時行情介面（SPEC §9.4「對外介面」）。
// 不論目前是 leader 或 follower，都回傳同樣的 candles、lastCandle、state。

import { computed, onScopeDispose, ref, shallowRef, toValue, watch, type MaybeRefOrGetter, type Ref } from 'vue'
import { CHANNEL_NAME, RealtimeCoordinator, type ChannelLike, type RealtimeState } from './coordinator'
import { RealtimeSocket, type Candle } from './socket'

export type { Candle } from './socket'
export type { RealtimeState } from './coordinator'

let coordinator: RealtimeCoordinator | null = null

function openChannel(): ChannelLike | null {
  return typeof BroadcastChannel !== 'undefined' ? new BroadcastChannel(CHANNEL_NAME) : null
}

export function getCoordinator(): RealtimeCoordinator {
  if (coordinator) return coordinator
  let storage: Storage | null
  try {
    storage = window.localStorage
  } catch {
    storage = null // 隱私模式等情況：任期 counter 改用 Date.now()
  }
  const c = new RealtimeCoordinator({
    channel: openChannel(),
    isVisible: () => document.visibilityState === 'visible',
    storage,
    createSocket: (onMessage, onConnection) => new RealtimeSocket(onMessage, onConnection),
  })
  document.addEventListener('visibilitychange', () => c.onVisibilityChange())
  window.addEventListener('focus', () => c.onFocus())
  window.addEventListener('pagehide', (event) => {
    // 進入 bfcache 時先釋放頻道與連線，還原（pageshow）時再接回同一個實例
    if (event.persisted) c.pause()
    else c.dispose()
  })
  window.addEventListener('pageshow', (event) => {
    if (event.persisted) c.resume(openChannel)
  })
  coordinator = c
  return c
}

/** 測試用：換掉單例 */
export function setCoordinator(c: RealtimeCoordinator | null) {
  coordinator = c
}

function useLeaderRefs(c: RealtimeCoordinator) {
  const isOwner = ref(c.isOwner)
  const hasOtherOwner = ref(c.hasOtherOwner)
  const isSuspended = ref(c.isSuspended)
  const off = c.onChange(() => {
    isOwner.value = c.isOwner
    hasOtherOwner.value = c.hasOtherOwner
    isSuspended.value = c.isSuspended
  })
  onScopeDispose(() => off())
  return { isOwner, hasOtherOwner, isSuspended }
}

export function useTabLeader(enabled: MaybeRefOrGetter<boolean>) {
  const c = getCoordinator()
  const refs = useLeaderRefs(c)
  const canStream = computed(() => Boolean(toValue(enabled)) && refs.isOwner.value)
  return { canStream, ...refs }
}

export interface UseRealtime {
  candles: Ref<Candle[]>
  lastCandle: Ref<Candle | null>
  state: Ref<RealtimeState>
  isOwner: Ref<boolean>
  hasOtherOwner: Ref<boolean>
}

/** symbol 為空字串時不訂閱（例如收盤後改用 REST） */
export function useRealtime(symbol: MaybeRefOrGetter<string>): UseRealtime {
  const c = getCoordinator()
  const candles = shallowRef<Candle[]>([])
  const lastCandle = shallowRef<Candle | null>(null)
  const state = ref<RealtimeState>('offline')
  const { isOwner, hasOtherOwner } = useLeaderRefs(c)
  let stop: (() => void) | null = null

  watch(
    () => toValue(symbol),
    (next) => {
      stop?.()
      stop = null
      candles.value = []
      lastCandle.value = null
      state.value = 'offline'
      if (!next) return
      stop = c.watch(next, {
        snapshot(rows) {
          candles.value = rows
          lastCandle.value = rows.at(-1) ?? null
        },
        candle(candle) {
          const rows = candles.value
          const last = rows.at(-1)
          // 同一分鐘的 K 棒會持續更新：取代最後一根，否則接在後面
          candles.value = last?.time === candle.time ? [...rows.slice(0, -1), candle] : [...rows, candle]
          lastCandle.value = candle
        },
        state(next) {
          state.value = next
        },
      })
    },
    { immediate: true },
  )

  onScopeDispose(() => stop?.())
  return { candles, lastCandle, state, isOwner, hasOtherOwner }
}
