import { mount } from '@vue/test-utils'
import { beforeEach, describe, expect, it, vi } from 'vitest'

const themeState = { isDefaultTheme: true }

vi.mock('@/stores', () => ({
  useStore: () => ({ theme: themeState }),
}))

import LogoIcon from '@/components/mk-logo/LogoIcon.vue'

describe('LogoIcon', () => {
  beforeEach(() => {
    themeState.isDefaultTheme = true
  })

  it('renders image with normalized css height for default theme', () => {
    const wrapper = mount(LogoIcon, { props: { height: 40 }, attrs: { 'data-test': 'logo' } })
    const img = wrapper.find('img')
    expect(img.exists()).toBe(true)
    expect(img.attributes('alt')).toBe('MaxKB')
    expect(img.attributes('data-test')).toBe('logo')
    expect(img.attributes('style')).toContain('height: 40px')
  })

  it('renders svg fallback for non-default theme and preserves css units', () => {
    themeState.isDefaultTheme = false
    const wrapper = mount(LogoIcon, { props: { height: '2rem' } })
    const svg = wrapper.find('svg')
    expect(svg.exists()).toBe(true)
    expect(svg.attributes('role')).toBe('img')
    expect(svg.attributes('style')).toContain('height: 2rem')
  })
})
