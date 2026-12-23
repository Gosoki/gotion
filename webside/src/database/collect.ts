/** 几张表合在一起：新建合集，或者往已有的表里并入一张。 */
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { dbs, listed, liveProps, rec } from '@/store/records'
import { canMap, fits, savedSources } from '@/store/sources'
import { commit } from '@/store/tx'
import { databaseOp, loadDatabase, pageTitle } from '@/store/workspace'
import type { Op, Page, Prop } from '@/types'
import { plain } from './links'
import { toText } from './values'

export const allTables = (): Page[] => [...rec.values()].filter((p) => p.kind === 'database' && listed(p)).sort((a, b) => b.updated_at - a.updated_at)
const originCol = () => ({ id: shortId(), name: t('来自'), type: 'formula' as const, config: { expression: 'table()' } })
const hasOrigin = (l: Prop[]) => l.some((p) => p.type === 'formula' && p.config.expression?.trim() === 'table()')

/** 新建一张合集：列取这几张表的并集，另加一列写着来自哪张表 */
export async function collect(ids: string[], title: string): Promise<string> {
  await Promise.all(ids.map((i) => loadDatabase(i)))
  const cols: Prop[] = []
  for (const i of ids) for (const p of liveProps(dbs.get(i)!)) if (canMap(p) && !cols.some((x) => fits(x, p) && x.name.trim().toLowerCase() === p.name.trim().toLowerCase())) cols.push(p)
  const clean = ({ mirror_id: _m, restrict: _r, ai: _a, ...c }: Record<string, any>) => c
  const op = databaseOp({
    title: title.trim() || ids.map((i) => pageTitle(rec.get(i))).join(' + ').slice(0, 200), icon: '🗂️', settings: { sources: ids.map((db) => ({ db })), new_in: ids[0]! },
    properties: [{ id: 'title', name: t('名称'), type: 'title' }, originCol(), ...cols.map((p) => ({ id: shortId(), name: p.name, type: p.type, config: clean(p.config) }))],
  })
  void commit(op, { label: t('新建合集') })
  return op.id
}
/** 并入一张表 */
export async function addSource(here: string, there: string) {
  await loadDatabase(there)
  const d = dbs.get(here)!, l = liveProps(d), ops: Op[] = [{ op: 'page.update', id: here, set: { settings: { sources: [...savedSources(here).filter((s) => s.db !== there), { db: there }] } } }]
  if (!hasOrigin(l)) { const c = originCol(); ops.push({ op: 'prop.create', database_id: here, ...c, position: posBetween(l.at(-1)?.position, null) }) }
  await commit(ops, { label: t('并入「{name}」', { name: pageTitle(rec.get(there)) }) })
}
/** 合并过的表导出 CSV：眼前的条目和列照样写出来。服务端的导出只认识条目自己的表。 */
export function csvOf(rows: Page[], props: Prop[]): string {
  const cols = props.filter((p) => p.type !== 'button')
  // 以 = + - @ 开头的格子在 Excel 里会被当公式执行，加前导单引号
  const cell = (s: string) => { const v = /^[=+@]|^-(?!\d)/.test(s) ? "'" + s : s; return /[",\n\r]/.test(v) ? `"${v.replaceAll('"', '""')}"` : v }
  return '\ufeff' + [cols.map((p) => cell(p.name)), ...rows.map((r) => cols.map((p) => cell(p.type === 'title' ? r.title : plain(toText(r, p)))))].map((l) => l.join(',')).join('\r\n') + '\r\n'
}
