/** 把若干行放到某个分组的某个位置（看板 / 列表 / 画廊共用）。 */
import { t } from '@/lib/i18n'
import { rec } from '@/store/records'
import { arrange, asRow, spots } from '@/store/sources'
import { commit } from '@/store/tx'
import { toast } from '@/store/ui'
import { can } from '@/store/workspace'
import type { Op, Page } from '@/types'
import type { DbCtx } from './ctx'
import type { Group } from './engine'

export function placeRows(db: DbCtx, ids: string[], o: { groups?: (Group | undefined)[]; list: Page[]; before?: string; from?: string }) {
  const rest = o.list.filter((r) => !ids.includes(r.id)), i = o.before ? rest.findIndex((r) => r.id === o.before) : rest.length, at = i < 0 ? rest.length : i
  const lo = rest[at - 1]?.position ?? null, hi0 = rest[at]?.position ?? null, hi = lo && hi0 && lo >= hi0 ? null : hi0
  const pos = spots(ids.length, lo, hi), sorted = !!db.config.value.sorts?.length, ops: Op[] = []
  ids.forEach((id, n) => {
    const raw = rec.get(id), r = raw && asRow(raw, db.id), mine = r?.db_id === db.id, set: Record<string, any> = {}
    for (const g of o.groups ?? []) {
      if (!g || g.value === undefined) continue
      const cur = r?.props?.[g.prop.id]
      // 多选 / 人员分组：从原来那一组拖到新组时只替换那一个值，其余保留
      const v = Array.isArray(g.value) && Array.isArray(cur) && mine && !cur.includes(g.value[0]) ? [...cur.filter((x: string) => x !== o.from), ...g.value] : Array.isArray(g.value) && Array.isArray(cur) && cur.includes(g.value[0]) ? cur : g.value
      if (JSON.stringify(cur ?? null) !== JSON.stringify(v ?? null)) set[g.prop.id] = v
    }
    if (mine ? !sorted : id !== db.id) ops.push(...arrange(db.id, [[id, pos[n]!]], can(db.id, 'edit')))
    if (Object.keys(set).length) ops.push({ op: 'page.props', id, via: db.id, set })
  })
  if (ops.length) void commit(ops, { label: t('移动') })
  else if (sorted) toast(t('当前按属性排序，手动顺序不会显示'), { action: { label: t('清除排序'), run: () => db.set({ sorts: undefined }) } })
}
