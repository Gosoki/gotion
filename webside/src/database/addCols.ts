/** 合并几张表时补列：把一张表的列照样加到另一张，两边自动对上。 */
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { dbs, liveProps, rec } from '@/store/records'
import { commit } from '@/store/tx'
import { toast } from '@/store/ui'
import { can, pageTitle } from '@/store/workspace'
import type { Op, Page, Prop } from '@/types'

export const canShape = (id: string) => can(id, 'edit') && !rec.get(id)?.settings?.locked
export function colOps(to: string, list: Prop[]): Op[] {
  const have = new Set(liveProps(dbs.get(to)!).map((p) => p.name))
  let last = liveProps(dbs.get(to)!).at(-1)?.position ?? null
  return list.map((p) => {
    let name = p.name
    for (let i = 1; have.has(name); i++) name = `${p.name} ${i}`
    have.add(name)
    const { mirror_id: _m, restrict: _r, ai: _a, ...config } = p.config
    return { op: 'prop.create', database_id: to, id: shortId(), name, type: p.type, config, position: (last = posBetween(last, null)) }
  })
}
/** 合并进来的条目，自己的表里没有这一列：问一句要不要加上，加完接着填 */
export function askColumn(row: Page, p: Prop, then: () => void) {
  const name = pageTitle(rec.get(row.from!)), ok = canShape(row.from!)
  toast(t('「{table}」里没有「{name}」这一列', { table: name, name: p.name }), ok ? { ms: 8000, action: { label: t('给「{table}」加上', { table: name }), run: () => { void commit(colOps(row.from!, [p]), { label: t('新建属性') }); then() } } } : {})
}
