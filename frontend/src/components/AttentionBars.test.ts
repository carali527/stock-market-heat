import { mount } from '@vue/test-utils'
import { describe, expect, it } from 'vitest'
import AttentionBars from './AttentionBars.vue'

describe('AttentionBars', () => {
  it('draws positive parts to the right and negative to the left with values (SPEC §3.2)', () => {
    const wrapper = mount(AttentionBars, { props: { parts: { volume: 1.12, move: -0.3 } } })
    expect(wrapper.text()).toContain('+1.1')
    expect(wrapper.text()).toContain('−0.3')
    const bars = wrapper.findAll('span[style]')
    expect(bars[0]!.attributes('style')).toContain('left: 50%')
    expect(bars[1]!.attributes('style')).toContain('right: 50%')
  })

  it('shows a dash when there is no score', () => {
    expect(mount(AttentionBars, { props: { parts: null } }).text()).toBe('—')
  })
})
