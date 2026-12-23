/** 合并几张表时补列：把一张表的列照样加到另一张。列 id 尽量用同一个，改了名字也对得上。 */
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { dbs, liveProps, rec } from '@/store/records'
import { savedSources } from '@/store/sources'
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
    return { op: 'prop.create', database_id: to, id: dbs.get(to)!.props.has(p.id) ? shortId() : p.id, name, type: p.type, config, position: (last = posBetween(last, null)) }
  })
}
/** 合并进来的条目，自己的表里没有这一列：问一句要不要加上，加完接着填 */
export function askColumn(row: Page, p: Prop, then: () => void) {
  const name = pageTitle(rec.get(row.from!)), ok = canShape(row.from!)
  toast(t('「{table}」里没有「{name}」这一列', { table: name, name: p.name }), ok ? { ms: 8000, action: { label: t('给「{table}」加上', { table: name }), run: () => {
    const ops = colOps(row.from!, [p]), l = savedSources(p.database_id)
    // 手动指定过「没有对应的列」，或者那边已经用掉了这个 id：直接写明对应到新列
    if (ops[0]!.id !== p.id || l.find((s) => s.db === row.from)?.map?.[p.id] !== undefined) ops.push({ op: 'page.update', id: p.database_id, set: { settings: { sources: l.map((s) => (s.db === row.from ? { ...s, map: { ...s.map, [p.id]: ops[0]!.id } } : s)) } } })
    void commit(ops, { label: t('新建属性') })
    then()
  } } } : {})
}
