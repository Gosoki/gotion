/** 命令面板里可执行的全部动作。新增功能时在这里登记一条，键盘用户就能用到。 */
import { Archive, ALargeSmall, CalendarDays, ArrowLeft, ArrowRight, Bell, Clock, Copy, CornerUpRight, Download, FilePlus2, Files, FileText, Hash, Home, Inbox, Keyboard, Languages, Layers, LayoutTemplate, Link2, Lock, LogOut, Merge, Moon, Package, MoveHorizontal, Palette, PanelLeft, PencilLine, Sparkles, Presentation, Printer, Redo2, Settings, Star, Sun, Trash2, Undo2, Upload, UserPlus, Users, Waypoints } from '@lucide/vue'
import { VIEW_ICONS } from '@/database/icons'
import { LOCALES, t } from '@/lib/i18n'
import { copyText, download, keyLabel } from '@/lib/util'
import { router } from '@/router'
import type { ViewType } from '@/types'
import { activePageId, openPage } from './nav'
import { archive, copyLink, renamePage, trash } from './pageMenu'
import { isFavorite, rec, ws } from './records'
import { logout } from './logout'
import { session, setLanguage } from './session'
import { suggesting, toggleSuggesting } from './suggesting'
import { canRedo, canUndo, commit, redo, undo } from './tx'
import { dark, panels, prefs, toast, toastError } from './ui'
import { can, canExport, createPage, databaseOp, duplicatePage, openWorkspace, pageTitle, toggleFavorite, viewLabel } from './workspace'

export interface Command { id: string; icon: any; label: string; hint?: string; group: string; words?: string; run: () => unknown }
export const ACCENTS = (): { id: string; name: string; color: string }[] => [
  { id: 'teal', name: t('墨青'), color: '#2f6f62' }, { id: 'blue', name: t('湖蓝'), color: '#2f6fb5' }, { id: 'violet', name: t('紫藤'), color: '#7352b5' }, { id: 'rose', name: t('蔷薇'), color: '#b8446d' }, { id: 'amber', name: t('琥珀'), color: '#a9660f' }, { id: 'ink', name: t('素墨'), color: '#38362f' },
]
export function commands(): Command[] {
  const id = activePageId.value, p = rec.get(id), out: Command[] = []
  const add = (group: string, list: (Omit<Command, 'group'> | false | undefined)[]) => { for (const c of list) if (c) out.push({ ...c, group }) }
  const admin = ['owner', 'admin'].includes(ws.info?.role ?? ''), guest = ws.info?.role === 'guest'
  if (p) {
    const s = p.settings ?? {}, edit = can(id, 'edit'), set = (k: string, v: unknown) => void commit({ op: 'page.update', id, set: { settings: { [k]: v } } }, { label: t('更改页面设置') })
    add(t('当前页面') + ' · ' + pageTitle(p), [
      { id: 'link', icon: Link2, label: t('复制链接'), hint: keyLabel('mod+alt+l'), words: 'copy link url', run: () => copyLink(id) },
      { id: 'copyid', icon: Hash, label: t('复制页面 ID'), words: 'copy id api', run: async () => { await copyText(id); toast(t('已复制')) } },
      { id: 'fav', icon: Star, label: isFavorite(id) ? t('取消收藏') : t('收藏'), words: 'favorite star', run: () => toggleFavorite(id) },
      edit && { id: 'rename', icon: PencilLine, label: t('重命名'), words: 'rename title', run: () => renamePage(id) },
      edit && { id: 'dup', icon: Copy, label: t('创建副本'), words: 'duplicate copy', run: () => { const n = duplicatePage(id); openPage(n) } },
      can(id, 'full') && { id: 'move', icon: CornerUpRight, label: t('移动到…'), words: 'move', run: () => { panels.move = [id] } },
      edit && { id: 'lock', icon: Lock, label: s.locked ? t('解锁页面') : t('锁定页面'), words: 'lock unlock', run: () => set('locked', s.locked ? null : true) },
      edit && { id: 'wide', icon: MoveHorizontal, label: s.full_width ? t('恢复标准宽度') : t('全宽显示'), words: 'full width wide', run: () => set('full_width', s.full_width ? null : true) },
      edit && p.kind === 'page' && { id: 'small', icon: ALargeSmall, label: s.small ? t('标准文字') : t('小号文字'), words: 'small text', run: () => set('small', s.small ? null : true) },
      { id: 'around', icon: Waypoints, label: t('在关系图里看'), words: 'graph links network guanxi', run: () => router.push({ path: '/graph', query: { root: id } }) },
      can(id, 'content') && p.kind === 'database' && { id: 'twins', icon: Merge, label: t('查找重复条目'), words: 'duplicate merge dedupe chongfu hebing', run: () => { panels.merge = { db: id } } },
      can(id, 'content') && { id: 'history', icon: Clock, label: p.kind === 'page' ? t('历史版本') : t('改动记录'), words: 'history version changes gaidong', run: () => { panels.history = id } },
      canExport() && { id: 'bundle', icon: Package, label: t('导出 Gotion 数据包'), words: 'export gotion backup bundle', run: () => download(`/api/pages/${id}/export?format=gotion`) },
      canExport() && { id: 'md', icon: Download, label: t('导出 Markdown'), words: 'export markdown', run: () => download(`/api/pages/${id}/export?format=md&subpages=true`) },
      p.kind === 'page' && can(id, 'content') && { id: 'suggest', icon: PencilLine, label: suggesting.has(id) ? t('退出建议模式') : t('建议模式'), hint: keyLabel('mod+alt+s'), words: 'suggest edits track changes jianyi 提案', run: () => toggleSuggesting(id) },
      p.kind === 'page' && { id: 'present', icon: Presentation, label: t('演示'), hint: keyLabel('mod+alt+p'), words: 'present slides yanshi slideshow スライド', run: () => { panels.presenting = id } },
      canExport() && { id: 'print', icon: Printer, label: t('打印 / 存为 PDF'), words: 'print pdf', run: () => window.open(`/api/pages/${id}/print`, '_blank') },
      edit && { id: 'archive', icon: Archive, label: p.archived_at ? t('取消归档') : t('归档'), words: 'archive guidang', run: () => archive([id], !p.archived_at) },
      edit && { id: 'trash', icon: Trash2, label: t('移到回收站'), words: 'delete trash remove', run: () => trash([id]) },
    ])
  }
  add(t('新建'), [
    { id: 'capture', icon: PencilLine, label: t('随手记一条'), hint: keyLabel('mod+alt+n'), words: 'quick capture note suishouji メモ', run: () => { panels.capture = true } },
    { id: 'new', icon: FilePlus2, label: t('新页面'), hint: keyLabel('alt+n'), words: 'new page create', run: () => openPage(createPage()) },
    p && p.kind === 'page' && can(id, 'edit') && { id: 'sub', icon: FilePlus2, label: t('在当前页面下新建子页面'), words: 'subpage child', run: () => openPage(createPage({ parent_id: id })) },
    ...(['table', 'board', 'calendar', 'timeline', 'gallery', 'list'] as ViewType[]).map((v) => ({ id: 'new-' + v, icon: VIEW_ICONS[v], label: t('新建数据库：{view}', { view: viewLabel(v) }), words: `new database ${v}`, run: () => { const o = databaseOp({ view: v }); void commit(o, { label: t('新建数据库') }); openPage(o.id) } })),
    { id: 'collect', icon: Layers, label: t('新建合集：几张表放在一起'), words: 'collection merge union tables heji hebing まとめ', run: () => { panels.collect = true } },
    { id: 'tpl', icon: LayoutTemplate, label: t('从模板新建…'), words: 'template', run: () => { panels.templates = {} } },
    { id: 'import', icon: Upload, label: t('导入…'), words: 'import csv markdown notion', run: () => { panels.importer = {} } },
  ])
  if (session.ai) add(t('常用操作'), [{ id: 'ask', icon: Sparkles, label: t('问 AI'), words: 'ask ai question wen 質問', run: () => { panels.ask = '' } }])
  add(t('前往'), [
    { id: 'home', icon: Home, label: t('首页'), words: 'home', run: () => router.push('/') },
    { id: 'library', icon: Files, label: t('所有页面'), words: 'library all pages', run: () => router.push('/library') },
    { id: 'calendar', icon: CalendarDays, label: t('日历'), words: 'calendar agenda schedule rili カレンダー', run: () => router.push('/calendar') },
    { id: 'graph', icon: Waypoints, label: t('关系图'), words: 'graph links network guanxi', run: () => router.push('/graph') },
    { id: 'inbox', icon: Inbox, label: t('收件箱'), hint: keyLabel('alt+i'), words: 'inbox notification', run: () => { panels.inbox = true } },
    { id: 'bin', icon: Trash2, label: t('回收站'), words: 'trash', run: () => { panels.trash = true } },
    { id: 'archived', icon: Archive, label: t('已归档的页面'), words: 'archive guidang', run: () => { panels.trash = 'archive' } },
    { id: 'back', icon: ArrowLeft, label: t('后退'), hint: keyLabel('mod+['), words: 'back', run: () => router.back() },
    { id: 'fwd', icon: ArrowRight, label: t('前进'), hint: keyLabel('mod+]'), words: 'forward', run: () => router.forward() },
    ...session.workspaces.filter((w) => w.id !== ws.info?.id).map((w) => ({ id: 'ws-' + w.id, icon: FileText, label: t('切换到「{name}」', { name: w.name }), words: 'switch workspace', run: () => router.push('/').then(() => openWorkspace(w.id)).catch(toastError) })),
  ])
  add(t('操作'), [
    canUndo() && { id: 'undo', icon: Undo2, label: t('撤销'), hint: keyLabel('mod+z'), words: 'undo', run: undo },
    canRedo() && { id: 'redo', icon: Redo2, label: t('重做'), hint: keyLabel('mod+shift+z'), words: 'redo', run: redo },
    { id: 'side', icon: PanelLeft, label: prefs.sidebarOpen ? t('收起侧边栏') : t('展开侧边栏'), hint: keyLabel('mod+\\'), words: 'sidebar toggle', run: () => { prefs.sidebarOpen = !prefs.sidebarOpen } },
    { id: 'theme', icon: dark.value ? Sun : Moon, label: dark.value ? t('切换到浅色') : t('切换到深色'), hint: keyLabel('mod+shift+l'), words: 'theme dark light', run: () => { prefs.theme = dark.value ? 'light' : 'dark' } },
    ...ACCENTS().filter((a) => a.id !== prefs.accent).map((a) => ({ id: 'accent-' + a.id, icon: Palette, label: t('主题色：{name}', { name: a.name }), words: `accent color ${a.id}`, run: () => { prefs.accent = a.id } })),
    ...LOCALES.map((l) => ({ id: 'lang-' + l.id, icon: Languages, label: `${t('语言')}：${l.name}`, words: `language ${l.id}`, run: () => setLanguage(l.id) })),
  ])
  add(t('设置'), [
    { id: 'set', icon: Settings, label: t('设置'), hint: keyLabel('mod+,'), words: 'settings preferences', run: () => { panels.settings = 'account' } },
    { id: 'notify', icon: Bell, label: t('通知设置'), words: 'notification', run: () => { panels.settings = 'preferences' } },
    admin && { id: 'invite', icon: UserPlus, label: t('邀请成员'), words: 'invite member', run: () => { panels.settings = 'members' } },
    !guest && { id: 'ts', icon: Users, label: t('团队空间'), words: 'teamspace', run: () => { panels.settings = 'teamspaces' } },
    { id: 'keys', icon: Keyboard, label: t('键盘快捷键'), hint: keyLabel('mod+/'), words: 'shortcut keyboard', run: () => { panels.shortcuts = true } },
    { id: 'logout', icon: LogOut, label: t('退出登录'), words: 'logout sign out', run: logout },
  ])
  return out
}
