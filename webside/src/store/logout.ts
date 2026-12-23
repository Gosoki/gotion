import { api } from '@/lib/api'
import { cacheWipe } from '@/lib/cache'
import { t } from '@/lib/i18n'
import { LEFT } from './session'
import { disconnect } from './socket'
import { drain } from './tx'
import { confirmBox } from './ui'
import { closeAllDocs, flushDocs } from './ydocs'

/** 单独成文件是为了能静态引用上面这些：临时去下载的话，断网时点了没有反应 */
export async function logout() {
  // 退出会清空本机缓存，先把没提交的改动送出去；送不出去就让人自己决定
  const done = (await Promise.all([drain(3000), flushDocs(3000)])).every(Boolean)
  if (!done && !(await confirmBox({ title: t('还有改动没有同步'), text: t('现在退出，这些改动会从这台设备上清除，无法找回。可以等网络恢复、同步完成后再退出。'), ok: t('仍然退出'), danger: true }))) return
  closeAllDocs()
  disconnect()
  await api('POST', '/auth/logout').catch((e) => { if (e.offline) localStorage.setItem(LEFT, '1') })
  await cacheWipe()
  location.href = '/login'
}
