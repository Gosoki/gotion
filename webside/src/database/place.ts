/** 把若干行放到某个分组的某个位置（看板 / 列表 / 画廊共用）。 */
import { t } from '@/lib/i18n'
import { rec } from '@/store/records'
import { arrange, asRow, spots } from '@/store/sources'
import { commit } from '@/store/tx'
import { toast } from '@/store/ui'
import { can } from '@/store/workspace'
import type { Op, Page } from '@/types'
import { diffDays, hasTime, parseDate, ymd, type DateValue } from '@/lib/dates'
import type { DbCtx } from './ctx'
import type { Group } from './engine'

/** 挪到某一组时，分组那一列该写成什么；undefined = 不用改。本来就在这一组里的只是换个位置，不能动它的值。 */
export function regroup(g: Group | undefined, row: Page | undefined, from?: string): unknown {
  if (!g || g.value === undefined) return undefined
  const cur = row?.props?.[g.prop.id], stay = !!row && g.rows.some((r) => r.id === row.id)
  if (Array.isArray(g.value)) {  // 多选、人员、关联：只替换原来那一组的值，其余保留
    if (!Array.isArray(cur)) return g.value
    const [to] = g.value as string[], v = cur.filter((x) => x === to || x !== from)
    const out = v.includes(to!) ? v : g.prop.config.limit === 1 ? [to] : [...v, to]
    return out.length === cur.length && out.every((x, i) => x === cur[i]) ? undefined : out
  }
  if (stay) return undefined
  if (g.prop.type === 'date' && g.value && cur?.start) {  // 换到别的日子：时刻、时长、提醒都留着
    const was = cur as DateValue, by = diffDays(parseDate(was.start), parseDate((g.value as DateValue).start))
    const move = (s: string) => { const d = parseDate(s); return hasTime(s) ? new Date(d.getFullYear(), d.getMonth(), d.getDate() + by, d.getHours(), d.getMinutes()).toISOString() : ymd(new Date(d.getFullYear(), d.getMonth(), d.getDate() + by)) }
    return { ...was, start: move(was.start), ...(was.end ? { end: move(was.end) } : {}) }
  }
  return JSON.stringify(cur ?? null) === JSON.stringify(g.value) ? undefined : g.value
}
export function placeRows(db: DbCtx, ids: string[], o: { groups?: (Group | undefined)[]; list: Page[]; before?: string; from?: string }) {
  const rest = o.list.filter((r) => !ids.includes(r.id)), i = o.before ? rest.findIndex((r) => r.id === o.before) : rest.length, at = i < 0 ? rest.length : i
  const lo = rest[at - 1]?.position ?? null, hi0 = rest[at]?.position ?? null, hi = lo && hi0 && lo >= hi0 ? null : hi0
  const pos = spots(ids.length, lo, hi), sorted = !!db.config.value.sorts?.length, ops: Op[] = []
  ids.forEach((id, n) => {
    const raw = rec.get(id), r = raw && asRow(raw, db.id), mine = r?.db_id === db.id, set: Record<string, any> = {}
    for (const g of o.groups ?? []) {
      const v = regroup(g, mine ? r : undefined, o.from)
      if (v !== undefined) set[g!.prop.id] = v
    }
    if (mine ? !sorted : id !== db.id) ops.push(...arrange(db.id, [[id, pos[n]!]], can(db.id, 'edit')))
    if (Object.keys(set).length) ops.push({ op: 'page.props', id, via: db.id, set })
  })
  if (ops.length) void commit(ops, { label: t('移动') })
  else if (sorted) toast(t('当前按属性排序，手动顺序不会显示'), { action: { label: t('清除排序'), run: () => db.set({ sorts: undefined }) } })
}
