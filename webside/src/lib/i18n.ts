import { ref, shallowRef } from 'vue'

export type Locale = 'zh' | 'ja' | 'en'
export const LOCALES: { id: Locale; name: string; tag: string }[] = [
  { id: 'zh', name: '简体中文', tag: 'zh-CN' }, { id: 'ja', name: '日本語', tag: 'ja-JP' }, { id: 'en', name: 'English', tag: 'en-US' },
]

function detect(): Locale {
  try {
    const p = JSON.parse(localStorage.getItem('gotion:prefs') ?? '{}')
    if (LOCALES.some((l) => l.id === p.locale)) return p.locale
  } catch { /* 读不到偏好时按浏览器语言 */ }
  const n = (typeof navigator === 'undefined' ? 'zh' : navigator.language).toLowerCase()
  return n.startsWith('ja') ? 'ja' : n.startsWith('en') ? 'en' : 'zh'
}

export const locale = ref<Locale>(detect())
export const localeTag = () => LOCALES.find((l) => l.id === locale.value)!.tag

/** 译文按语言单独成块，中文用户不下载。键是中文原文；同字异义的键带「¦语境」后缀，中文界面不显示。 */
const dict = shallowRef<Record<string, string>>({})
const FILES = { ja: () => import('@/locales/ja.json'), en: () => import('@/locales/en.json') }

export async function setLocale(l: Locale) {
  const next = l === 'zh' ? {} : ((await FILES[l]().catch(() => ({ default: {} }))).default as Record<string, string>)
  dict.value = next
  locale.value = l
  if (typeof document !== 'undefined') document.documentElement.lang = localeTag()
}

/** 首屏渲染前等它，避免先闪一下中文 */
export const localeReady = setLocale(locale.value)

/** 英文数量为 1 时用单数：1 pages → 1 page，1 more replies → 1 more reply */
const ONE = /\b1 ((?:[a-z]+ )?[a-z]{3,}?)(ies|(?<=ch|sh|x|ss)es|(?<![su])s)\b/i
/** 以中文原文为键：代码可读，缺译时自然回退到中文；tests/i18n.test.ts 保证三种语言不漏。 */
export function t(s: string, params?: Record<string, string | number>): string {
  const at = s.indexOf('¦')
  let out = dict.value[s] ?? (at < 0 ? s : s.slice(0, at))
  if (params) out = out.replace(/\{(\w+)\}/g, (m, k) => (k in params ? String(params[k]) : m))
  if (locale.value === 'en' && params && Object.values(params).some((x) => x === 1)) out = out.replace(ONE, (_, w: string, e: string) => `1 ${w}${e.toLowerCase() === 'ies' ? 'y' : ''}`)
  return out
}
