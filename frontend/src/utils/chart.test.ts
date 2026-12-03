import { describe, expect, it } from 'vitest'
import { presetRange, useKlineRange } from '@/composables/useKline'
import { formatBarTime, isIntraday, toChartTime } from './chart'

describe('chart time (SPEC §9.3：時區固定為 Asia/Taipei)', () => {
  it('shifts intraday timestamps so the UTC axis shows Taipei time', () => {
    const t = toChartTime('2026-12-01T09:00:00.000+08:00', true) as number
    expect(new Date(t * 1000).toISOString()).toBe('2026-12-01T09:00:00.000Z')
  })

  it('uses plain dates for daily bars', () => {
    expect(toChartTime('2026-11-30', false)).toBe('2026-11-30')
    expect(formatBarTime('2026-11-30', false)).toBe('2026/11/30')
  })

  it('knows which timeframes are intraday', () => {
    expect(isIntraday('D')).toBe(false)
    expect(isIntraday('5')).toBe(true)
  })
})

describe('useKlineRange (SPEC §3.5：預設日 K 約 6 個月、分 K 為當日)', () => {
  it('defaults to 6 months of daily bars', () => {
    const k = useKlineRange('2026-11-30')
    expect(k.tf.value).toBe('D')
    expect(k.range.value).toEqual({ from: '2026-05-30', to: '2026-11-30' })
  })

  it('leaves the intraday day to the backend unless a day is picked', () => {
    const k = useKlineRange('2026-11-30')
    k.setTimeframe('5')
    expect(k.range.value).toEqual({})
    k.day.value = '2026-11-27'
    expect(k.range.value).toEqual({ from: '2026-11-27', to: '2026-11-27' })
  })

  it('switches presets with the timeframe and supports custom ranges over a year', () => {
    const k = useKlineRange('2026-11-30')
    k.setTimeframe('M')
    expect(k.preset.value).toBe('5y')
    k.setCustom('2023-01-01', '2026-11-30')
    expect(k.range.value).toEqual({ from: '2023-01-01', to: '2026-11-30' })
    expect(presetRange('1y', '2026-02-28')).toEqual({ from: '2025-02-28', to: '2026-02-28' })
  })
})
