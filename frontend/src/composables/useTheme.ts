import { ref } from 'vue'

// 深色模式：預設淺色，不跟隨作業系統；使用者手動切換後記在 localStorage（SPEC §3.1）
export const THEME_KEY = 'stock-market-heat:theme'

const isDark = ref(false)

function apply() {
  isDark.value = localStorage.getItem(THEME_KEY) === 'dark'
  document.documentElement.classList.toggle('dark', isDark.value)
}

let listening = false

export function useTheme() {
  if (!listening) {
    listening = true
    apply()
    // 其他分頁切換時同步
    window.addEventListener('storage', (event) => {
      if (event.key === THEME_KEY) apply()
    })
  }

  function toggle() {
    if (isDark.value) localStorage.removeItem(THEME_KEY)
    else localStorage.setItem(THEME_KEY, 'dark')
    apply()
  }

  return { isDark, toggle }
}
