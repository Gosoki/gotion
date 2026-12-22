import { reactive } from 'vue'
import { api, get, patch, setUnauthorizedHandler } from '@/lib/api'
import { cacheGet, cacheSet, cacheWipe } from '@/lib/cache'
import { LOCALES, locale, t, type Locale } from '@/lib/i18n'
import type { Me, WsInfo } from '@/types'
import { changeLocale, confirmBox } from './ui'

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

export async function loadSession(): Promise<void> {
  try {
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
export async function logout() {
  const { disconnect } = await import('./socket'), { closeAllDocs, flushDocs } = await import('./ydocs'), { drain } = await import('./tx')
  // 退出会清空本机缓存，先把没提交的改动送出去；送不出去就让人自己决定
  const done = (await Promise.all([drain(3000), flushDocs(3000)])).every(Boolean)
  if (!done && !(await confirmBox({ title: t('还有改动没有同步'), text: t('现在退出，这些改动会从这台设备上清除，无法找回。可以等网络恢复、同步完成后再退出。'), ok: t('仍然退出'), danger: true }))) return
  closeAllDocs()
  disconnect()
  await api('POST', '/auth/logout').catch(() => {})
  await cacheWipe()
  location.href = '/login'
}
setUnauthorizedHandler(() => {
  // 没登录的访客看公开页时，个别接口返回 401 属于正常，不该赶去登录
  if (session.user && !location.pathname.startsWith('/login')) location.href = '/login?next=' + encodeURIComponent(location.pathname + location.search)
})
