import { beforeEach, describe, expect, it, vi } from 'vitest'

// useTheme 在模組層記住狀態，每個測試重新載入模組
async function load() {
  vi.resetModules()
  const mod = await import('./useTheme')
  return { ...mod, theme: mod.useTheme() }
}

beforeEach(() => {
  localStorage.clear()
  document.documentElement.className = ''
})

describe('useTheme', () => {
  it('defaults to light (SPEC §3.1)', async () => {
    const { theme } = await load()
    expect(theme.isDark.value).toBe(false)
    expect(document.documentElement.classList.contains('dark')).toBe(false)
  })

  it('remembers dark after toggling', async () => {
    const { theme, THEME_KEY } = await load()
    theme.toggle()
    expect(theme.isDark.value).toBe(true)
    expect(document.documentElement.classList.contains('dark')).toBe(true)
    expect(localStorage.getItem(THEME_KEY)).toBe('dark')
  })

  it('clears the stored choice when toggled back to light', async () => {
    const { theme, THEME_KEY } = await load()
    theme.toggle()
    theme.toggle()
    expect(theme.isDark.value).toBe(false)
    expect(localStorage.getItem(THEME_KEY)).toBeNull()
  })

  it('applies a stored dark choice on load', async () => {
    localStorage.setItem('stock-market-heat:theme', 'dark')
    const { theme } = await load()
    expect(theme.isDark.value).toBe(true)
  })
})
