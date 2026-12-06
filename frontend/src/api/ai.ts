import { apiGet, apiPost } from './client'
import type { AiQuota, ScreenerQuery } from './types'

export const fetchAiQuota = () => apiGet<AiQuota>('/api/ai/quota')

export interface TextToFilter {
  filter: ScreenerQuery
  explanation: string
  remainingToday: number
}

/** M7：自然語言轉篩選條件（SPEC §8.4） */
export const textToFilter = (text: string) => apiPost<TextToFilter>('/api/ai/screener-from-text', { text })
