import type { MenuItem } from '@/store/ui'
import type { Role, WsRole } from '@/types'
import { t } from './i18n'

export const ROLES: Role[] = ['full', 'edit', 'content', 'comment', 'view']
export const roleLabel = (r: Role) => ({ full: t('完全访问'), edit: t('可编辑'), content: t('可编辑内容'), comment: t('可评论'), view: t('可查看') })[r]
export const roleDesc = (r: Role) => ({ full: t('编辑、分享、移动和删除'), edit: t('编辑内容与结构，不能改分享'), content: t('编辑正文和条目，不能改属性与视图'), comment: t('查看并留言'), view: t('只能查看') })[r]
export const wsRoleLabel = (r: WsRole) => ({ owner: t('所有者'), admin: t('管理员'), member: t('成员'), guest: t('访客') })[r]
export const roleMenu = (cur: Role | null, set: (r: Role | null) => unknown, o: { only?: Role[]; none?: string } = {}): MenuItem[] => [
  ...(o.only ?? ROLES).map((r) => ({ label: roleLabel(r), desc: roleDesc(r), checked: cur === r, run: () => set(r) })),
  ...(o.none ? [{ divider: true }, { label: o.none, danger: cur !== null, checked: cur === null, run: () => set(null) }] : []),
]
