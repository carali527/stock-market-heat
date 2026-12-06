import { describe, expect, it } from 'vitest'
import {
  attentionLevel,
  formatAttention,
  formatDate,
  formatLots,
  formatPct,
  formatRelative,
  formatValueYi,
  trendClass,
} from './format'

describe('format', () => {
  it('formats signed percentages', () => {
    expect(formatPct(4.6123)).toBe('+4.61%')
    expect(formatPct(-1.2)).toBe('−1.20%')
    expect(formatPct(0)).toBe('0.00%')
    expect(formatPct(-0.001)).toBe('0.00%')
    expect(formatPct(null)).toBe('—')
  })

  it('formats attention with sign and one decimal (SPEC §3.2)', () => {
    expect(formatAttention(2.57)).toBe('+2.6')
    expect(formatAttention(-1.04)).toBe('−1.0')
    expect(formatAttention(0.02)).toBe('0.0')
  })

  it('maps attention score to level text', () => {
    expect(attentionLevel(2)).toBe('顯著高於近 20 日')
    expect(attentionLevel(1.99)).toBe('高於近 20 日')
    expect(attentionLevel(1)).toBe('高於近 20 日')
    expect(attentionLevel(-1)).toBe('和近 20 日相近')
    expect(attentionLevel(-1.01)).toBe('低於近 20 日')
    expect(attentionLevel(null)).toBe('資料不足')
  })

  it('formats value and volume units', () => {
    expect(formatValueYi(1218868665413)).toBe('12,189 億')
    expect(formatValueYi(530000000)).toBe('5.3 億')
    expect(formatValueYi(38_500_000)).toBe('3,850 萬')
    expect(formatLots(67300182)).toBe('67,300 張')
    expect(formatDate('2026-11-30')).toBe('2026/11/30')
  })

  it('uses red for up and green for down', () => {
    expect(trendClass(1)).toBe('text-up')
    expect(trendClass(-1)).toBe('text-down')
    expect(trendClass(0)).not.toMatch(/up|down/)
  })

  it('formats relative time', () => {
    const now = new Date('2026-11-30T20:00:00+08:00')
    expect(formatRelative('2026-11-30T18:00:00+08:00', now)).toBe('2 小時前')
    expect(formatRelative('2026-11-30T19:59:30+08:00', now)).toBe('剛剛')
    expect(formatRelative('2026-11-28T20:00:00+08:00', now)).toBe('2 天前')
  })
})
