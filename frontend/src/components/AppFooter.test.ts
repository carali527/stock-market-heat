import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import AppFooter from './AppFooter.vue'

describe('AppFooter', () => {
  it('shows the disclaimer and every data source', () => {
    const text = mount(AppFooter).text()
    expect(text).toContain('不構成任何投資建議')
    for (const source of ['臺灣證券交易所', '證券櫃檯買賣中心', '富果 Fugle', '鉅亨網', 'Yahoo 股市']) {
      expect(text).toContain(source)
    }
  })
})
