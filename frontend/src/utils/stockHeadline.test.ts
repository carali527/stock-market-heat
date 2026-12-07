import { describe, expect, it } from 'vitest'
import { headline } from './stockHeadline'

const snapshot = { asOf: '2026-12-04', close: 100, change: 1, changePct: 1 }

describe('headline', () => {
  it('uses the same-day close after the market closes', () => {
    const quote = { date: '2026-12-07', close: 103, change: 3, changePct: 3 }
    expect(headline({ ...snapshot, quote })).toEqual({ date: '2026-12-07', close: 103, change: 3, changePct: 3 })
  })

  it('falls back to the snapshot and its date when there is no same-day close', () => {
    expect(headline({ ...snapshot, quote: null })).toEqual({
      date: '2026-12-04',
      close: 100,
      change: 1,
      changePct: 1,
    })
  })
})
