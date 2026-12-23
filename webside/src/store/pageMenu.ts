/** 页面的通用操作菜单：侧边栏、顶栏、卡片、搜索结果共用同一份。 */
import { Archive, ArchiveRestore, ArrowUpRight, Copy, LayoutTemplate, CornerUpRight, Link2, PanelRight, PencilLine, Star, StarOff, Trash2, Waypoints } from '@lucide/vue'
import { newId } from '@/lib/ids'
import { t } from '@/lib/i18n'
import { copyText, keyLabel } from '@/lib/util'
import { currentPageId, openPage, pageUrl, peek, closePeek } from './nav'
import { ancestors, isFavorite, isInside, rec } from './records'
import { commit } from './tx'
import { panels, promptBox, toast, type MenuItem } from './ui'
import { can, duplicatePage, pageTitle, toggleFavorite, trashPages } from './workspace'
import { router } from '@/router'

export async function renamePage(id: string) {
  const p = rec.get(id)
  const v = await promptBox({ title: t('重命名'), input: { value: p?.title ?? '', placeholder: t('无标题') } })
  if (v !== null && v !== p?.title) void commit({ op: 'page.update', id, set: { title: v.trim() } }, { label: t('重命名') })
}
export async function copyLink(id: string, hash = '') { await copyText(pageUrl(id, hash)); toast(t('链接已复制')) }

/** 删除：不弹确认，因为随时可以撤销；正在看的页面被删时退到上级。 */
export function trash(ids: string[]) {
  const cur = currentPageId.value
  if (peek.value && ids.some((i) => isInside(peek.value!.id, i))) closePeek()
  const hit = cur && ids.find((i) => isInside(cur, i))
  if (hit) {
    const up = ancestors(hit).at(-1)
    void router.push(up ? `/p/${up.id}` : '/')
  }
  trashPages(ids, () => { if (hit) openPage(cur) })
}
/** 归档：从侧边栏、搜索和表格里收起来，内容与链接都还在。 */
export function archive(ids: string[], on = true) {
  const flip = (v: boolean) => commit(ids.map((id) => ({ op: 'page.archive', id, on: v })), { label: v ? t('归档') : t('取消归档') })
  void flip(on)
  toast(on ? (ids.length > 1 ? t('已归档 {n} 个页面', { n: ids.length }) : t('「{name}」已归档', { name: pageLabel(ids[0]!) })) : t('已取消归档'), { action: { label: t('撤销'), run: () => void flip(!on) } })
}
/** 复制一份作为模板；原页面不变。模板不出现在页面树里，在模板库的「我的模板」中使用。 */
export function saveAsTemplate(id: string) {
  const nid = newId()
  void commit([{ op: 'page.duplicate', id, new_id: nid, title: rec.get(id)?.title ?? '' }, { op: 'page.update', id: nid, set: { is_template: true } }], { label: t('存为模板') })
  toast(t('已存为模板'), { action: { label: t('查看'), run: () => { panels.templates = {} } } })
}
export function pageMenu(id: string, o: { rename?: () => void } = {}): MenuItem[] {
  const p = rec.get(id)
  if (!p) return []
  const edit = can(id, 'edit'), fav = isFavorite(id)
  return [
    { icon: PanelRight, label: t('在侧边打开'), hint: t('{k}点击', { k: keyLabel('alt') }), run: () => openPage(id, 'side') },
    { icon: ArrowUpRight, label: t('在新标签页打开'), run: () => openPage(id, 'tab') },
    { divider: true },
    { icon: fav ? StarOff : Star, label: fav ? t('取消收藏') : t('收藏'), run: () => toggleFavorite(id) },
    { icon: Link2, label: t('复制链接'), run: () => copyLink(id) },
    { icon: Waypoints, label: t('在关系图里看'), run: () => router.push({ path: '/graph', query: { root: id } }) },
    { divider: true },
    { icon: PencilLine, label: t('重命名'), disabled: !edit, run: () => (o.rename ? o.rename() : renamePage(id)) },
    { icon: Copy, label: t('创建副本'), disabled: !edit, run: () => { const n = duplicatePage(id); if (!p.db_id) openPage(n) } },
    ...(p.db_id || p.is_template ? [] : [{ icon: LayoutTemplate, label: t('存为模板'), disabled: !edit, run: () => saveAsTemplate(id) }]),
    { icon: CornerUpRight, label: t('移动到…'), disabled: !can(id, 'full'), run: () => { panels.move = [id] } },
    { divider: true },
    ...(p.is_template ? [] : [{ icon: p.archived_at ? ArchiveRestore : Archive, label: p.archived_at ? t('取消归档') : t('归档'), disabled: !edit, run: () => archive([id], !p.archived_at) }]),
    { icon: Trash2, label: t('移到回收站'), danger: true, disabled: !edit, run: () => trash([id]) },
  ]
}
export const pageLabel = (id: string) => pageTitle(rec.get(id))
