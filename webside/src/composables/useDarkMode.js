import { ref, watch } from 'vue'

const isDark = ref(false)

function initDarkMode() {
  const saved = localStorage.getItem('dark-mode')
  if (saved !== null) {
    isDark.value = saved === 'true'
  } else {
    isDark.value = window.matchMedia('(prefers-color-scheme: dark)').matches
  }
  applyDark()
}

function applyDark() {
  document.documentElement.classList.toggle('dark', isDark.value)
}

function toggleDark() {
  isDark.value = !isDark.value
  localStorage.setItem('dark-mode', String(isDark.value))
  applyDark()
}

watch(isDark, applyDark)

export function useDarkMode() {
  return { isDark, initDarkMode, toggleDark }
}
