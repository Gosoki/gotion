import type { ClipSource } from '@/lib/clip'
import { reactive, ref, shallowReactive, watch } from 'vue'
import { setLocale, type Locale } from '@/lib/i18n'
import { newId } from '@/lib/ids'

// ── 偏好（本机即时生效，登录后同步到账号）─────────────────
export interface Prefs {
  theme: 'system' | 'light' | 'dark'
  accent: string
  contrast: boolean
  locale?: Locale
  sidebarWidth: number
  sidebarOpen: boolean
  weekStart: 0 | 1
  peekWidth: number
  spellcheck: boolean
  expanded: string[]
  collapsedSections: string[]
}
const DEFAULTS: Prefs = { theme: 'system', accent: 'teal', contrast: false, sidebarWidth: 256, sidebarOpen: true, weekStart: 1, peekWidth: 760, spellcheck: false, expanded: [], collapsedSections: [] }
function load(): Prefs {
  try { return { ...DEFAULTS, ...JSON.parse(localStorage.getItem('gotion:prefs') ?? '{}') } } catch { return { ...DEFAULTS } }
}
export const prefs = reactive<Prefs>(load())
export const dark = ref(false)
const media = typeof matchMedia === 'undefined' ? null : matchMedia('(prefers-color-scheme: dark)'), sharp = typeof matchMedia === 'undefined' ? null : matchMedia('(prefers-contrast: more)')
function applyTheme() {
  dark.value = prefs.theme === 'dark' || (prefs.theme === 'system' && !!media?.matches)
  document.documentElement.dataset.theme = dark.value ? 'dark' : 'light'
  document.documentElement.dataset.accent = prefs.accent
  document.documentElement.toggleAttribute('data-contrast', prefs.contrast || !!sharp?.matches)
}
if (typeof document !== 'undefined') {
  applyTheme()
  media?.addEventListener('change', applyTheme)
  sharp?.addEventListener('change', applyTheme)
  watch(prefs, () => { localStorage.setItem('gotion:prefs', JSON.stringify(prefs)); applyTheme() }, { deep: true })
}
export function changeLocale(l: Locale) { prefs.locale = l; void setLocale(l) }

// ── 提示 ─────────────────────────────────────────────────
export interface Toast { id: string; text: string; kind: 'info' | 'error' | 'success'; action?: { label: string; run: () => void }; progress?: number }
export const toasts = reactive<Toast[]>([])
export function toast(text: string, opts: Partial<Omit<Toast, 'id' | 'text'>> & { ms?: number } = {}): Toast {
  const x: Toast = reactive({ id: newId(), text, kind: opts.kind ?? 'info', action: opts.action, progress: opts.progress })
  const dup = toasts.findIndex((o) => o.text === text)
  if (dup >= 0) toasts.splice(dup, 1)
  toasts.push(x)
  if (toasts.length > 4) toasts.shift()
  if (opts.progress === undefined) setTimeout(() => dismiss(x), opts.ms ?? (opts.action ? 7000 : opts.kind === 'error' ? 6000 : 3200))
  return x
}
export function dismiss(x: Toast) { const i = toasts.findIndex((o) => o.id === x.id); if (i >= 0) toasts.splice(i, 1) }
export const toastError = (e: unknown) => { if ((e as Error)?.name !== 'AbortError') toast((e as Error)?.message || String(e), { kind: 'error' }) }

// ── 确认 / 输入对话框 ────────────────────────────────────
export interface Ask { title: string; text?: string; ok?: string; danger?: boolean; input?: { value: string; placeholder?: string; type?: string }; resolve: (v: string | boolean | null) => void }
export const asking = ref<Ask | null>(null)
export const confirmBox = (o: Omit<Ask, 'resolve' | 'input'>) => new Promise<boolean>((r) => { asking.value = { ...o, resolve: (v) => r(!!v) } })
export const promptBox = (o: Omit<Ask, 'resolve'>) => new Promise<string | null>((r) => { asking.value = { ...o, input: o.input ?? { value: '' }, resolve: (v) => r(typeof v === 'string' ? v : null) } })

// ── 菜单（命令式打开，锚定到元素或坐标）─────────────────
export interface MenuItem {
  key?: string; label?: string; icon?: any; emoji?: string; hint?: string; danger?: boolean; checked?: boolean; disabled?: boolean; desc?: string; color?: string
  run?: (e: Event) => unknown; children?: MenuItem[] | (() => MenuItem[]); divider?: boolean; title?: string; toggle?: boolean; keep?: boolean
}
export type Anchor = Element | { x: number; y: number } | DOMRect
export interface MenuState { id: string; anchor: Anchor; items: () => MenuItem[]; placement?: string; search?: boolean | string; width?: number; onClose?: () => void }
export const menu = ref<MenuState | null>(null)
export function openMenu(anchor: Anchor | Event, items: MenuItem[] | (() => MenuItem[]), o: Partial<Omit<MenuState, 'id' | 'anchor' | 'items'>> = {}) {
  let a: Anchor
  if (anchor instanceof Event) {
    anchor.preventDefault()
    const m = anchor as MouseEvent
    a = m.type === 'contextmenu' ? { x: m.clientX, y: m.clientY } : (m.currentTarget as Element) ?? { x: m.clientX, y: m.clientY }
  } else a = anchor
  menu.value?.onClose?.()
  menu.value = { id: newId(), anchor: a, items: typeof items === 'function' ? items : () => items, ...o }
}
export function closeMenu() { const m = menu.value; menu.value = null; m?.onClose?.() }

// ── 全局面板 ─────────────────────────────────────────────
export const panels = shallowReactive({
  palette: false as boolean | 'commands', settings: '' as string, templates: null as null | { parent_id?: string; teamspace_id?: string; replace?: string }, importer: null as null | { parent_id?: string; teamspace_id?: string }, clip: null as null | ClipSource,
  capture: false, collect: false, ask: null as string | null, recording: false, inbox: false, trash: false as boolean | 'archive', comments: false, history: null as string | null, viewers: null as string | null, person: null as null | { id: string; at: Anchor }, presenting: null as string | null, shortcuts: false, sidebarMobile: false, move: null as string[] | null, merge: null as null | { db: string; ids?: string[] },
})
/** 正在打开的预览（侧边 / 居中），由路由的 query 驱动。 */
export const isMobile = ref(false)
if (typeof window !== 'undefined') {
  const f = () => { isMobile.value = innerWidth < 760 }
  f()
  addEventListener('resize', f)
}
