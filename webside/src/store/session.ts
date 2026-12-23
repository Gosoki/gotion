import { reactive } from 'vue'
import { api, get, patch, setUnauthorizedHandler } from '@/lib/api'
import { cacheGet, cacheSet } from '@/lib/cache'
import { LOCALES, locale, type Locale } from '@/lib/i18n'
import type { Me, WsInfo } from '@/types'
import { changeLocale } from './ui'

export const session = reactive({
  ready: false,
  user: null as Me | null,
  workspaces: [] as WsInfo[],
  firstRun: false,
  allowSignup: true,
  hasLegacy: false,
  allowWorkspaceCreate: true,
  maxUploadMb: 200,
  map: { tiles: '', attribution: '', link: '', search: false },
  /** 管理员配置了模型服务才有 */
  ai: false,
  /** 同上，语音转文字 */
  stt: false,
  /** 单点登录按钮上的名字，空 = 没开 */
  sso: '',
  offline: false,
})

/** 断网时退出的：服务端那边还登录着，下次连上先补上注销 */
export const LEFT = 'gotion:logout'
export const forgetLogout = () => localStorage.removeItem(LEFT)
export async function loadSession(): Promise<void> {
  try {
    if (localStorage.getItem(LEFT)) { await api('POST', '/auth/logout').catch((e) => { if (e.offline) throw e }); forgetLogout() }
    const b = await get('/boot')
    applyBoot(b)
    // 语言跟着账号走：在别的设备上改过，这里也跟着变。断网用的是旧缓存，不据此切换
    const l = LOCALES.find((x) => x.id === b.user?.settings?.locale)?.id
    if (l && l !== locale.value) changeLocale(l)
    session.offline = false
    if (b.user) cacheSet('session', b)
  } catch (e) {
    // 断网时用上次的会话信息继续工作
    const cached = await cacheGet<any>('session')
    if (!cached) throw e
    applyBoot(cached)
    session.offline = true
  }
  session.ready = true
}
function applyBoot(b: any) {
  session.user = b.user
  session.workspaces = b.workspaces
  session.firstRun = b.first_run
  session.allowSignup = b.allow_signup
  session.hasLegacy = b.has_legacy
  session.allowWorkspaceCreate = b.allow_workspace_create ?? true
  session.maxUploadMb = b.max_upload_mb ?? 200
  session.ai = !!b.ai
  session.stt = !!b.stt
  session.sso = b.sso ?? ''
  if (b.map) session.map = b.map
  const s = b.user?.settings ?? {}
  const tz = -new Date().getTimezoneOffset()
  if (b.user && s.tz_offset !== tz) saveMe({ settings: { tz_offset: tz } }).catch(() => {})
}
export async function saveMe(p: { name?: string; avatar?: string | null; settings?: Record<string, unknown> }) {
  session.user = await patch<Me>('/me', p)
}
export function setLanguage(l: Locale) {
  changeLocale(l)
  if (session.user) saveMe({ settings: { locale: l } }).catch(() => {})
}
setUnauthorizedHandler(() => {
  // 没登录的访客看公开页时，个别接口返回 401 属于正常，不该赶去登录
  if (session.user && !location.pathname.startsWith('/login')) location.href = '/login?next=' + encodeURIComponent(location.pathname + location.search)
})
