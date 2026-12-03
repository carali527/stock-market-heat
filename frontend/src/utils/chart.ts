import type { Time, UTCTimestamp } from 'lightweight-charts'
import type { Timeframe } from '@/api/types'

// lightweight-charts 一律以 UTC 顯示時間軸；分 K 平移 +8 小時，畫面上就是台北時間（SPEC §9.3）
const TAIPEI_OFFSET_SECONDS = 8 * 3600

export const isIntraday = (tf: Timeframe) => !['D', 'W', 'M'].includes(tf)

export function toChartTime(time: string, intraday: boolean): Time {
  if (!intraday) return time.slice(0, 10) as Time
  return (Math.floor(Date.parse(time) / 1000) + TAIPEI_OFFSET_SECONDS) as UTCTimestamp
}

/** K 棒的時間文字：日 K 為日期，分 K 為台北時間 */
export function formatBarTime(time: string, intraday: boolean): string {
  if (!intraday) return time.slice(0, 10).replaceAll('-', '/')
  const d = new Date(time)
  return d.toLocaleString('zh-TW', {
    timeZone: 'Asia/Taipei',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  })
}

export const CHART_COLORS = {
  up: '#d93a3a',
  down: '#12895e',
  upVolume: 'rgba(217, 58, 58, 0.45)',
  downVolume: 'rgba(18, 137, 94, 0.45)',
  line: '#12795f',
}
