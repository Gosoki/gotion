/** 通知：实时到达时弹出提示，标签页在后台时用系统通知。 */
import { t } from '@/lib/i18n'
import type { Notice } from '@/types'
import { openPage } from './nav'
import { member } from './records'
import { panels, toast } from './ui'
import { noticeBus } from './workspace'

export function noticeText(n: Notice): string {
  const name = member(n.actor_id)?.name ?? t('有人')
  return ({ mention: t('{name} 提到了你', { name }), comment: t('{name} 发表了评论', { name }), reply: t('{name} 回复了讨论', { name }), assign: t('{name} 把「{prop}」指派给了你', { name, prop: n.data.prop ?? '' }), share: t('{name} 与你分享了页面', { name }), access: t('{name} 想访问这个页面', { name }), reminder: t('提醒时间到了'), verify: t('页面验证到期，请确认内容是否仍然准确'), automation: n.data.message || t('自动化通知') } as Record<string, string>)[n.type] ?? n.type
}
export const openNotice = (n: Notice) => { if (n.page_id) openPage(n.page_id, 'full', n.data.discussion_id ? `d-${n.data.discussion_id}` : '') }
noticeBus.add((n: Notice) => {
  if (panels.inbox) return
  const go = () => { if (n.type === 'access') panels.inbox = true; else openNotice(n) }
  const text = noticeText(n), title = n.page_title ?? n.data.title ?? ''
  if (document.hidden && 'Notification' in window && Notification.permission === 'granted') {
    const x = new Notification(text, { body: [title, n.data.text].filter(Boolean).join('\n'), tag: n.id, icon: '/icon.svg' })
    x.onclick = () => { focus(); go(); x.close() }
  } else toast(title ? `${text} · ${title}` : text, { action: n.page_id ? { label: t('查看'), run: go } : undefined })
})
