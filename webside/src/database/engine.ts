/**
 * 数据库计算引擎：取值、公式、汇总、筛选、排序、分组、列统计。
 * 全部在本地内存完成，上万行也是即时响应，断网可用。
 */
import { addDays, addMonths, DAY, fmt, formatDate, formatDay, parseDate, startOfWeek, ymd, type DateValue } from '@/lib/dates'
import { placeName } from '@/lib/geo'
import { localeTag, t } from '@/lib/i18n'
import { backlinksOf } from '@/store/backlinks'
import { dbs, dbState, member, rec, type DbState } from '@/store/records'
import { session } from '@/store/session'
import { rowsOf, strayOption } from '@/store/sources'
import { prefs } from '@/store/ui'
import { loadDatabase, page, pageTitle } from '@/store/workspace'
import type { FilterGroup, FilterNode, FilterRule, Option, Page, Prop, PropType, SortRule, ViewConfig } from '@/types'
import { plain, TOKEN } from './links'
import { isDate, isEmpty, mkDate, num, run, text, toDate, truthy, type FDate, type FPage, type Val } from './formula/run'

// ── 取值 ─────────────────────────────────────────────────
const person = (id: string): Val => { const m = member(id); return m ? { $: 'person', id, name: m.name, email: m.email } : { $: 'person', id, name: t('已离开的成员'), email: '' } }
const asPage = (id: string): FPage | null => { const p = page(id); return p && !p.trashed_at ? { $: 'page', id, title: pageTitle(p) } : null }
export const options = (p: Prop): Option[] => p.config.options ?? []
export const optionOf = (p: Prop, id: string): Option | undefined => (id ? options(p).find((o) => o.id === id) ?? strayOption(p, id) : undefined)
const requested = new Set<string>()
/** 关联到的数据库还没加载时触发加载；加载完成后响应式地重新计算 */
export function ensureDb(id: string | undefined): DbState | undefined {
  if (!id) return undefined
  const d = dbState(id)
  if (d.state.status === 'idle' && !requested.has(id)) { requested.add(id); void loadDatabase(id).catch(() => {}).finally(() => requested.delete(id)) }
  return d
}
/** 正在算的格子，和这一次计算里已经算好的。
 *  同一格又绕回自己才算循环，层数再多也照算；算过的不重算，否则几张表互相汇总时要算的次数会成倍翻。
 *  只在一次计算内有效：留到下次的话，界面就不知道该在什么时候重算。 */
const busy = new Set<string>(), done = new Map<string, { v?: Val; e?: unknown }>()
function once(row: Page, p: Prop, loop: () => Val, fn: () => Val): Val {
  const k = `${row.id}:${p.database_id}:${p.id}`, hit = done.get(k)
  if (hit) { if ('e' in hit) throw hit.e; return hit.v! }
  if (busy.has(k) || busy.size > 600) return loop()  // 上限只为不撑爆调用栈
  busy.add(k)
  try { const v = fn(); done.set(k, { v }); return v } catch (e) { done.set(k, { e }); throw e } finally { busy.delete(k); if (!busy.size) done.clear() }
}
/** 公式、汇总看到的值（选项已翻成名称）。 */
export function valueOf(row: Page, p: Prop): Val {
  const v = row.props?.[p.id]
  switch (p.type) {
    case 'title': return row.title
    case 'number': return typeof v === 'number' ? v : null
    case 'checkbox': return !!v
    case 'select': case 'status': return v ? (optionOf(p, v)?.name ?? null) : p.type === 'status' ? (options(p)[0]?.name ?? null) : null
    case 'multi_select': return ((v ?? []) as string[]).map((x) => optionOf(p, x)?.name).filter((x): x is string => !!x)
    case 'date': return toDate(v)
    case 'person': return ((v ?? []) as string[]).map(person)
    case 'relation': case 'page_ref': return ((v ?? []) as string[]).map(asPage).filter((x): x is FPage => !!x)
    case 'backlinks': return backlinksOf(row).map(asPage).filter((x): x is FPage => !!x)
    case 'files': return ((v ?? []) as { name: string }[]).map((f) => f.name)
    case 'created_time': return mkDate(new Date(row.created_at))
    case 'updated_time': return mkDate(new Date(row.updated_at))
    case 'created_by': return person(row.created_by)
    case 'updated_by': return person(row.updated_by)
    case 'unique_id': return row.from && !uniqueId(row, p) ? null : row.num ?? null
    case 'formula': return formula(row, p)
    case 'rollup': return rollup(row, p)
    case 'button': return null
    case 'text': return v ? plain(v as string) : null
    case 'place': return placeName(v as any) || null
    default: return (v as string) ?? null
  }
}
export function propByRef(d: DbState | undefined, ref: string): Prop | undefined { return d?.props.get(ref) ?? [...(d?.props.values() ?? [])].find((x) => !x.deleted_at && x.name === ref) }
/** 条目原本所在的表 */
export const tableOf = (id: string): Val => { const d = rec.get(id)?.db_id; return d ? asPage(d) : null }
/** 错误以 { error } 抛给单元格显示，不影响其他列 */
export function formula(row: Page, p: Prop): Val {
  if (!p.config.expression) return null
  return once(row, p, () => { throw new Error('cycle') }, () => run(p.config.expression, {
    now: () => new Date(), weekStart: prefs.weekStart, id: () => row.id, table: (pg) => tableOf(pg?.id ?? row.id),
    prop: (ref, pg) => {
      const r = pg ? rec.get(pg.id) : row
      if (!r?.db_id) return pg && (ref === 'title' || ref === 'Name') ? pageTitle(r) : null
      const x = propByRef(pg ? ensureDb(r.db_id) : dbs.get(r.db_id), ref)
      if (!x) throw new Error(`unknown_prop:${ref}`)
      return valueOf(r, x)
    },
  }))
}
/** 能拿来汇总的列：固定关联、自由链接、反向链接，以及写着 [[链接]] 的文本。 */
export const LINKS: PropType[] = ['relation', 'page_ref', 'backlinks', 'text']
export function linkIds(row: Page, p: Prop): string[] {
  if (p.type === 'backlinks') return backlinksOf(row)
  const v = row.props?.[p.id]
  return p.type === 'text' ? [...new Set([...String(v ?? '').matchAll(TOKEN)].map((m) => m[1]!))] : ((v ?? []) as string[])
}
/** 汇总看哪张表的哪一列。固定关联只有一张表；别的链接可能指向好几张，由 target_db 选定，没选就全都算，这时只看得到标题。 */
export function rollupTarget(p: Prop): { rel: Prop; from: string | null; target: Prop } | null {
  const d = dbs.get(p.database_id), rel = d?.props.get(p.config.relation_prop)
  if (!rel || !LINKS.includes(rel.type)) return null
  const from = ((rel.type === 'relation' ? rel.config.database_id : p.config.target_db) as string | undefined) ?? null
  const target = from ? ensureDb(from)?.props.get(p.config.target_prop) : [...d!.props.values()].find((x) => x.type === 'title')
  return target ? { rel, from, target } : null
}
export function rollup(row: Page, p: Prop): Val {
  const look = rollupTarget(p)
  if (!look) return null
  const { rel, from, target } = look
  return once(row, p, () => null, () => {
    const rows = linkIds(row, rel).map((id) => page(id)).filter((x): x is Page => !!x && !x.trashed_at && (!from || x.db_id === from))
    const fn = (p.config.fn as string) ?? 'show_original'
    if (fn === 'show_original' || fn === 'show_unique') {
      const all = rows.flatMap((r) => { const v = valueOf(r, target); return isEmpty(v) ? [] : Array.isArray(v) ? v : [v] })
      return fn === 'show_unique' ? all.filter((v, i) => all.findIndex((o) => text(o) === text(v)) === i) : all
    }
    return calc(fn, rows, target)
  })
}
/** 不抛错的取值，供筛选排序使用 */
export const safeValue = (row: Page, p: Prop): Val => { try { return valueOf(row, p) } catch { return null } }

// ── 显示 ─────────────────────────────────────────────────
export function formatNumber(n: number, c: Record<string, any> = {}): string {
  const d = c.decimals === undefined || c.decimals === null ? undefined : Number(c.decimals)
  const o: Intl.NumberFormatOptions = { minimumFractionDigits: d, maximumFractionDigits: d ?? 12, useGrouping: c.format !== 'plain' && c.format !== undefined }
  if (/^[A-Z]{3}$/.test(c.format ?? '')) Object.assign(o, { style: 'currency', currency: c.format, minimumFractionDigits: d, maximumFractionDigits: d ?? (Number.isInteger(n) ? 0 : undefined), currencyDisplay: 'narrowSymbol' })
  if (c.format === 'percent') Object.assign(o, { style: 'percent', maximumFractionDigits: d ?? 2 })
  return nf(o).format(n)
}
const nfs = new Map<string, Intl.NumberFormat>()
const nf = (o: Intl.NumberFormatOptions) => { const k = localeTag() + JSON.stringify(o); let f = nfs.get(k); if (!f) nfs.set(k, (f = new Intl.NumberFormat(localeTag(), o))); return f }
/** 合并进来的条目用它自己那张表的编号，免得和本表的撞号 */
export const uniqueId = (row: Page, p: Prop) => {
  const own = row.from ? [...(dbs.get(row.from)?.props.values() ?? [])].find((x) => x.type === 'unique_id' && !x.deleted_at) : p
  return row.num && own ? `${own.config.prefix ? own.config.prefix + '-' : ''}${row.num}` : ''
}
/** 任意单元格的纯文本：复制、搜索、卡片摘要都用它 */
export function display(row: Page, p: Prop): string {
  if (p.type === 'unique_id') return uniqueId(row, p)
  if (p.type === 'date') return formatDate(row.props?.[p.id] as DateValue, p.config.format)
  if (p.type === 'checkbox') return row.props?.[p.id] ? t('是') : t('否')
  let v: Val
  try { v = valueOf(row, p) } catch { return '' }
  return showVal(v, p)
}
export function showVal(v: Val, p?: Prop): string {
  if (typeof v === 'number') return formatNumber(v, p?.config)
  if (isDate(v)) return formatDate({ start: v.time ? v.start.toISOString() : ymd(v.start), ...(v.end ? { end: v.time ? v.end.toISOString() : ymd(v.end) } : {}) }, p?.config.format)
  if (Array.isArray(v)) return v.map((x) => showVal(x, p)).join(', ')
  if (typeof v === 'boolean') return v ? '✓' : ''
  return text(v)
}

// ── 筛选 ─────────────────────────────────────────────────
export type OpKind = 'text' | 'number' | 'select' | 'multi' | 'date' | 'check' | 'files'
/** 公式和汇总按实际结果类型决定可用的条件 */
export function kindOf(p: Prop): OpKind {
  const M: Partial<Record<PropType, OpKind>> = { number: 'number', unique_id: 'number', select: 'select', status: 'select', multi_select: 'multi', person: 'multi', relation: 'multi', page_ref: 'multi', backlinks: 'multi', created_by: 'multi', updated_by: 'multi', date: 'date', created_time: 'date', updated_time: 'date', checkbox: 'check', files: 'files' }
  if (M[p.type]) return M[p.type]!
  if (p.type === 'formula' || p.type === 'rollup') {
    const k = resultKind(p)
    return k === 'number' ? 'number' : k === 'date' ? 'date' : k === 'boolean' ? 'check' : 'text'
  }
  return 'text'
}
const kinds = new Map<string, string>()
export function resultKind(p: Prop): string {
  const key = p.id + JSON.stringify(p.config)
  const hit = kinds.get(key)
  if (hit) return hit
  if (p.type === 'rollup' && !['show_original', 'show_unique', 'earliest', 'latest'].includes(p.config.fn)) return 'number'
  const d = dbs.get(p.database_id)
  if (!d) return 'text'
  for (const r of rowsOf(d).slice(0, 60)) {
    const v = safeValue(r, p), x = Array.isArray(v) ? v[0] : v
    if (x === undefined || isEmpty(x ?? null)) continue
    const k = typeof x === 'number' ? 'number' : typeof x === 'boolean' ? 'boolean' : isDate(x!) ? 'date' : 'text'
    kinds.set(key, k)
    return k
  }
  return 'text'
}
export const OPS: Record<OpKind, string[]> = {
  text: ['contains', 'not_contains', 'is', 'is_not', 'starts', 'ends', 'empty', 'not_empty'], number: ['eq', 'neq', 'gt', 'lt', 'gte', 'lte', 'empty', 'not_empty'], select: ['is', 'is_not', 'empty', 'not_empty'], multi: ['contains', 'not_contains', 'empty', 'not_empty'],
  date: ['is', 'before', 'after', 'on_or_before', 'on_or_after', 'between', 'within', 'empty', 'not_empty'], check: ['is', 'is_not'], files: ['empty', 'not_empty'],
}
export const opLabel = (op: string, k?: OpKind): string => ({
  contains: t('包含'), not_contains: t('不包含'), is: k === 'date' ? t('是¦日期') : t('等于'), is_not: t('不等于'), starts: t('开头是'), ends: t('结尾是'), empty: t('为空'), not_empty: t('不为空'), eq: '=', neq: '≠', gt: '>', lt: '<', gte: '≥', lte: '≤',
  before: t('早于'), after: t('晚于'), on_or_before: t('不晚于'), on_or_after: t('不早于'), between: t('介于'), within: t('相对今天'),
} as Record<string, string>)[op] ?? op
export const isGroup = (n: FilterNode): n is FilterGroup => 'and' in n || 'or' in n
export const NO_VALUE = new Set(['empty', 'not_empty'])
export const DATE_REL = ['today', 'tomorrow', 'yesterday', 'week_ago', 'week_from', 'month_ago', 'month_from'] as const
export const dateRelLabel = (k: string): string => ({ today: t('今天'), tomorrow: t('明天'), yesterday: t('昨天'), week_ago: t('一周前'), week_from: t('一周后'), month_ago: t('一个月前'), month_from: t('一个月后') } as Record<string, string>)[k] ?? (k ? formatDay(parseDate(k)) : '')
export function resolveDay(k: string): Date {
  const n = new Date(), d = new Date(n.getFullYear(), n.getMonth(), n.getDate())
  switch (k) {
    case 'today': return d
    case 'tomorrow': return addDays(d, 1)
    case 'yesterday': return addDays(d, -1)
    case 'week_ago': return addDays(d, -7)
    case 'week_from': return addDays(d, 7)
    case 'month_ago': return addMonths(d, -1)
    case 'month_from': return addMonths(d, 1)
    default: return parseDate(k)
  }
}
/** 「过去 3 周 / 本月 / 未来 7 天」→ [起, 止) */
export function withinRange(v: { dir: 'past' | 'this' | 'next'; n?: number; unit: string }): [Date, Date] {
  const d = resolveDay('today'), n = Math.max(1, Number(v.n ?? 1)), add = (x: Date, k: number) => (v.unit === 'day' ? addDays(x, k) : v.unit === 'week' ? addDays(x, 7 * k) : v.unit === 'month' ? addMonths(x, k) : addMonths(x, 12 * k))
  if (v.dir === 'this') { const s = v.unit === 'week' ? startOfWeek(d, prefs.weekStart) : v.unit === 'month' ? new Date(d.getFullYear(), d.getMonth(), 1) : v.unit === 'year' ? new Date(d.getFullYear(), 0, 1) : d; return [s, add(s, 1)] }
  return v.dir === 'past' ? [add(d, -n), addDays(d, 1)] : [d, addDays(add(d, n), 1)]
}
/** 筛选条件里还没填值的规则不参与计算，边填边看结果时列表不会突然清空 */
export const isActive = (r: FilterRule) => NO_VALUE.has(r.op) || (r.value !== undefined && r.value !== null && r.value !== '' && !(Array.isArray(r.value) && !r.value.length))
const ids = (row: Page, p: Prop): string[] => (p.type === 'created_by' ? [row.created_by] : p.type === 'updated_by' ? [row.updated_by] : p.type === 'backlinks' ? backlinksOf(row) : ((row.props?.[p.id] ?? []) as string[]).filter((i) => !rec.get(i)?.trashed_at))
function test(row: Page, p: Prop, r: FilterRule): boolean {
  const k = kindOf(p), raw = row.props?.[p.id]
  if (k === 'select') {
    const v: string | undefined = raw ?? (p.type === 'status' ? options(p)[0]?.id : undefined)
    if (r.op === 'empty') return !v
    if (r.op === 'not_empty') return !!v
    const want = Array.isArray(r.value) ? (r.value as string[]) : [r.value as string], o = v ? optionOf(p, v) : undefined
    const hit = !!v && want.some((x) => x === v || (x?.startsWith?.('group:') && (o?.group ?? 'todo') === x.slice(6)))
    return r.op === 'is_not' ? !hit : hit
  }
  if (k === 'multi') {
    const have = ids(row, p)
    if (r.op === 'empty') return !have.length
    if (r.op === 'not_empty') return have.length > 0
    const want = (Array.isArray(r.value) ? r.value : [r.value]).map((x: string) => (x === 'me' ? session.user?.id : x))
    const hit = want.some((x) => have.includes(x!))
    return r.op === 'not_contains' ? !hit : hit
  }
  if (k === 'check') { const v = p.type === 'checkbox' ? !!raw : truthy(safeValue(row, p)); return (r.op === 'is') === (v === (r.value === true || r.value === 'true')) }
  if (k === 'files') return (r.op === 'empty') === !(raw as unknown[] | undefined)?.length
  const v = safeValue(row, p)
  if (r.op === 'empty') return isEmpty(v)
  if (r.op === 'not_empty') return !isEmpty(v)
  if (k === 'number') {
    if (isEmpty(v)) return r.op === 'neq'
    const a = num(Array.isArray(v) ? v[0]! : v), b = Number(r.value)
    return { eq: a === b, neq: a !== b, gt: a > b, lt: a < b, gte: a >= b, lte: a <= b }[r.op] ?? true
  }
  if (k === 'date') {
    const x = (Array.isArray(v) ? v[0] : v) as FDate | null
    if (!isDate(x!)) return false
    const s = x.start, e = x.end ?? x.start, day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
    if (r.op === 'within') { const [a, b] = withinRange(r.value); return s < b && e >= a }
    if (r.op === 'between') { const w = r.value as [string, string]; return (!w[0] || day(e) >= day(resolveDay(w[0]))) && (!w[1] || day(s) <= day(resolveDay(w[1]))) }
    const w = day(resolveDay(r.value)), a = day(s), b = day(e)
    return { is: a <= w && b >= w, before: a < w, after: b > w, on_or_before: a <= w, on_or_after: b >= w }[r.op] ?? true
  }
  const a = text(v).toLowerCase(), b = String(r.value).toLowerCase()
  return { contains: a.includes(b), not_contains: !a.includes(b), is: a === b, is_not: a !== b, starts: a.startsWith(b), ends: a.endsWith(b) }[r.op] ?? true
}
/** 条件填完整、属性也还在，才算数；没填完的规则不参与 */
const isLive = (n: FilterGroup | FilterRule, props: Map<string, Prop>): boolean => (isGroup(n) ? (n.and ?? n.or ?? []).some((x) => isLive(x, props)) : isActive(n) && !!props.get(n.prop) && !props.get(n.prop)!.deleted_at)
export function matches(row: Page, f: FilterGroup | undefined, props: Map<string, Prop>): boolean {
  if (!f) return true
  const all = !!f.and, list = f.and ?? f.or ?? []
  let any = false, seen = false
  for (const n of list) {
    if (!isLive(n, props)) continue
    const ok = isGroup(n) ? matches(row, n, props) : test(row, props.get(n.prop)!, n)
    seen = true
    if (all && !ok) return false
    if (ok) any = true
  }
  return all || !seen || any
}
/** 至少有一条填完整的条件；没填完的规则不该算命中 */
export const hasActive = (f?: FilterGroup): boolean => (f?.and ?? f?.or ?? []).some((x) => (isGroup(x) ? hasActive(x) : isActive(x)))
export const countRules = (f?: FilterGroup): number => (f?.and ?? f?.or ?? []).reduce((n, x) => n + (isGroup(x) ? countRules(x) : 1), 0)
/** 在筛选过的视图里新建时，自动填上能满足条件的值——新行不会一建出来就消失 */
export function defaultsFrom(f: FilterGroup | undefined, props: Map<string, Prop>): Record<string, any> {
  const out: Record<string, any> = {}
  for (const n of f?.and ?? (f?.or?.length === 1 ? f.or : [])) {
    if (isGroup(n)) { Object.assign(out, defaultsFrom(n, props)); continue }
    const p = props.get(n.prop)
    if (!p || !isActive(n)) continue
    const first = Array.isArray(n.value) ? n.value[0] : n.value
    if (p.type === 'select' || p.type === 'status') { if (n.op === 'is') out[p.id] = String(first).startsWith('group:') ? options(p).find((o) => (o.group ?? 'todo') === String(first).slice(6))?.id : first } else if (['multi_select', 'person', 'relation', 'page_ref'].includes(p.type)) { if (n.op === 'contains') out[p.id] = [first === 'me' ? session.user!.id : first] } else if (p.type === 'checkbox') { if (n.op === 'is') out[p.id] = n.value === true || undefined } else if (p.type === 'date') { if (['is', 'on_or_after', 'on_or_before'].includes(n.op)) out[p.id] = { start: ymd(resolveDay(n.value)) }; else if (n.op === 'within') out[p.id] = { start: ymd(new Date()) } } else if (p.type === 'number') { if (['eq', 'gte', 'lte'].includes(n.op)) out[p.id] = Number(n.value) } else if (['text', 'url', 'email', 'phone'].includes(p.type) && (n.op === 'is' || n.op === 'contains')) out[p.id] = String(n.value)
  }
  for (const k of Object.keys(out)) if (out[k] === undefined) delete out[k]
  return out
}

// ── 排序 ─────────────────────────────────────────────────
let coll: Intl.Collator | null = null, collTag = ''
const collator = () => { if (!coll || collTag !== localeTag()) { collTag = localeTag(); coll = new Intl.Collator(collTag, { numeric: true, sensitivity: 'base' }) } return coll }
type Key = string | number | null
function sortKey(row: Page, p: Prop): Key {
  const raw = row.props?.[p.id]
  switch (p.type) {
    case 'title': return row.title || null
    case 'select': case 'status': { const i = options(p).findIndex((o) => o.id === raw); return i < 0 ? (p.type === 'status' ? 0 : null) : i }
    case 'multi_select': { const i = options(p).findIndex((o) => o.id === raw?.[0]); return i < 0 ? null : i }
    case 'checkbox': return raw ? 1 : 0
    case 'created_time': return row.created_at
    case 'updated_time': return row.updated_at
    case 'unique_id': return row.num ?? null
    case 'number': return raw ?? null
  }
  const v = safeValue(row, p), x = Array.isArray(v) ? (v[0] ?? null) : v
  if (isEmpty(x)) return null
  return typeof x === 'number' ? x : typeof x === 'boolean' ? +x : isDate(x) ? x.start.getTime() : text(v)
}
export function sortRows(rows: Page[], sorts: SortRule[] | undefined, props: Map<string, Prop>): Page[] {
  const by = (sorts ?? []).map((s) => ({ p: props.get(s.prop), d: s.dir === 'desc' ? -1 : 1 })).filter((x): x is { p: Prop; d: number } => !!x.p && !x.p.deleted_at)
  const c = collator()
  if (!by.length) return rows.sort((a, b) => (a.position < b.position ? -1 : a.position > b.position ? 1 : a.id < b.id ? -1 : 1))
  // 先算好排序键：比较函数里反复求值会让公式列慢几十倍
  const keyed = rows.map((r) => ({ r, k: by.map((b) => sortKey(r, b.p)) }))
  keyed.sort((x, y) => {
    for (let i = 0; i < by.length; i++) {
      const a = x.k[i]!, b = y.k[i]!
      if (a === b) continue
      if (a === null || a === undefined) return 1  // 空值永远排在最后
      if (b === null || b === undefined) return -1
      const n = typeof a === 'number' && typeof b === 'number' ? a - b : c.compare(String(a), String(b))
      if (n) return n * by[i]!.d
    }
    return x.r.position < y.r.position ? -1 : x.r.position > y.r.position ? 1 : 0
  })
  return keyed.map((x) => x.r)
}

// ── 分组 ─────────────────────────────────────────────────
export interface Group { key: string; label: string; color?: string; rows: Page[]; value: any; prop: Prop; user?: string; page?: string }
export const GROUPABLE: PropType[] = ['select', 'status', 'multi_select', 'person', 'checkbox', 'date', 'relation', 'text', 'number', 'title', 'url', 'email', 'phone', 'created_time', 'updated_time', 'created_by', 'updated_by', 'formula', 'rollup']
const NONE = '~none'
function dateBucket(d: Date, by = 'day'): [string, string] {
  if (by === 'relative') {
    const n = Math.round((new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime() - resolveDay('today').getTime()) / DAY)
    const L: [boolean, string, string][] = [[n < -30, '0', t('更早')], [n < -7, '1', t('过去 30 天')], [n < -1, '2', t('过去 7 天')], [n === -1, '3', t('昨天')], [n === 0, '4', t('今天')], [n === 1, '5', t('明天')], [n <= 7, '6', t('未来 7 天')], [n <= 30, '7', t('未来 30 天')], [true, '8', t('更晚')]]
    const x = L.find((l) => l[0])!
    return [x[1], x[2]]
  }
  if (by === 'year') return [String(d.getFullYear()), String(d.getFullYear())]
  if (by === 'month') return [ymd(d).slice(0, 7), fmt(d, { year: 'numeric', month: 'long' })]
  if (by === 'week') { const s = startOfWeek(d, prefs.weekStart); return [ymd(s), `${formatDay(s)} – ${formatDay(addDays(s, 6))}`] }
  return [ymd(d), formatDay(d, 'relative')]
}
export function groupRows(rows: Page[], p: Prop, g: NonNullable<ViewConfig['group']>): Group[] {
  const map = new Map<string, Group>(), add = (key: string, make: () => Omit<Group, 'key' | 'rows' | 'prop'>) => { let x = map.get(key); if (!x) map.set(key, (x = { key, rows: [], prop: p, ...make() })); return x }
  const nums = new Set<string>()  // 按数字分的组：按大小排，不按字面排
  const none = () => add(NONE, () => ({ label: t('没有{name}', { name: p.name }), value: null }))
  const T = p.type, byGroup = T === 'status' && g.by === 'group'
  if (T === 'select' || T === 'multi_select') { if (T === 'select' || T === 'multi_select') none(); for (const o of options(p)) add(o.id, () => ({ label: o.name, color: o.color, value: T === 'select' ? o.id : [o.id] })) }
  if (T === 'status') { if (byGroup) for (const s of STATUS) add(s, () => ({ label: statusGroup(s), color: { todo: 'gray', doing: 'blue', done: 'green' }[s], value: options(p).find((o) => (o.group ?? 'todo') === s)?.id })); else for (const o of [...options(p)].sort((a, b) => STATUS.indexOf(a.group ?? 'todo') - STATUS.indexOf(b.group ?? 'todo'))) add(o.id, () => ({ label: o.name, color: o.color, value: o.id })) }
  if (T === 'checkbox') { add('0', () => ({ label: t('未勾选'), value: null })); add('1', () => ({ label: t('已勾选'), value: true })) }
  for (const r of rows) {
    const raw = r.props?.[p.id]
    if (T === 'select') { (raw && map.get(raw) ? map.get(raw)! : none()).rows.push(r); continue }
    if (T === 'status') { const o = optionOf(p, raw) ?? options(p)[0]; (o ? map.get(byGroup ? (o.group ?? 'todo') : o.id) ?? none() : none()).rows.push(r); continue }
    if (T === 'multi_select') { const have = ((raw ?? []) as string[]).filter((x) => map.has(x)); if (!have.length) none().rows.push(r); for (const x of have) map.get(x)!.rows.push(r); continue }
    if (T === 'checkbox') { map.get(raw ? '1' : '0')!.rows.push(r); continue }
    if (T === 'person' || T === 'created_by' || T === 'updated_by') { const l = ids(r, p); if (!l.length) none().rows.push(r); for (const u of l) add(u, () => ({ label: member(u)?.name ?? t('已离开的成员'), value: [u], user: u })).rows.push(r); continue }
    if (T === 'relation') { const l = ids(r, p); if (!l.length) none().rows.push(r); for (const x of l) add(x, () => ({ label: pageTitle(page(x)), value: [x], page: x })).rows.push(r); continue }
    const v = safeValue(r, p), x = Array.isArray(v) ? (v[0] ?? null) : v
    if (isEmpty(x) || (typeof x === 'string' && !x.trim())) { none().rows.push(r); continue }
    if (isDate(x)) { const [k, label] = dateBucket(x.start, g.by ?? 'relative'); add(k, () => ({ label, value: T === 'date' ? { start: ymd(x.start) } : undefined })).rows.push(r); continue }
    if (typeof x === 'number') { const step = Number(g.by) || 0; const lo = step ? Number((Math.floor(Number((x / step).toPrecision(12))) * step).toPrecision(12)) : x; nums.add(String(lo)); add(String(lo), () => ({ label: step ? `${formatNumber(lo, p.config)} – ${formatNumber(Number((lo + step).toPrecision(12)), p.config)}` : formatNumber(x, p.config), value: T === 'number' ? lo : undefined })).rows.push(r); continue }
    const s = g.by === 'alpha' ? [...text(x).trim()][0]!.toUpperCase() : text(x)
    add(s, () => ({ label: s, value: g.by === 'alpha' || T === 'formula' || T === 'rollup' || T === 'title' ? undefined : s })).rows.push(r)
  }
  let out = [...map.values()]
  if (!['select', 'multi_select', 'status', 'checkbox'].includes(T)) out.sort((a, b) => (a.key === NONE ? 1 : b.key === NONE ? -1 : nums.has(a.key) && nums.has(b.key) ? Number(a.key) - Number(b.key) : collator().compare(a.page || a.user ? a.label : a.key, b.page || b.user ? b.label : b.key)))
  if (g.order?.length) { const i = (k: string) => { const n = g.order!.indexOf(k); return n < 0 ? 1e6 : n }; out = out.map((x, n) => ({ x, n })).sort((a, b) => i(a.x.key) - i(b.x.key) || a.n - b.n).map((o) => o.x) }
  if (g.sort === 'desc') out.reverse()
  if (g.hide_empty) out = out.filter((x) => x.rows.length)
  return out
}
export const STATUS = ['todo', 'doing', 'done'] as const
export const statusGroup = (s: string): string => ({ todo: t('待办'), doing: t('进行中'), done: t('完成¦状态') } as Record<string, string>)[s] ?? s
export const isDone = (row: Page, p: Prop | undefined): boolean => !!p && (p.type === 'checkbox' ? !!row.props?.[p.id] : p.type === 'status' ? optionOf(p, row.props?.[p.id])?.group === 'done' : false)

// ── 列统计 ───────────────────────────────────────────────
export function calcOptions(p: Prop): string[] {
  const k = kindOf(p), base = ['count_all', 'count_values', 'count_unique', 'count_empty', 'count_not_empty', 'percent_empty', 'percent_not_empty']
  if (k === 'number') return [...base, 'sum', 'average', 'median', 'min', 'max', 'range']
  if (k === 'date') return [...base, 'earliest', 'latest', 'date_range']
  if (k === 'check') return ['count_all', 'checked', 'unchecked', 'percent_checked', 'percent_unchecked']
  if (p.type === 'status') return [...base, 'percent_done']
  return base
}
export const calcLabel = (f: string): string => ({
  count_all: t('总数'), count_values: t('值的数量'), count_unique: t('不同值'), count_empty: t('空'), count_not_empty: t('非空'), percent_empty: t('空占比'), percent_not_empty: t('非空占比'), sum: t('求和'), average: t('平均'), median: t('中位数'), min: t('最小'), max: t('最大'), range: t('极差'),
  earliest: t('最早'), latest: t('最晚'), date_range: t('跨度'), checked: t('已勾选'), unchecked: t('未勾选'), percent_checked: t('勾选占比'), percent_unchecked: t('未勾选占比'), percent_done: t('完成占比'), show_original: t('显示原值'), show_unique: t('显示不同值'),
} as Record<string, string>)[f] ?? f
export function calc(fn: string, rows: Page[], p: Prop): Val {
  if (fn === 'count_all') return rows.length
  const vals = rows.map((r) => safeValue(r, p)), k = kindOf(p)
  if (k === 'check') { const n = vals.filter(truthy).length; return fn === 'checked' ? n : fn === 'unchecked' ? rows.length - n : rows.length ? (fn === 'percent_checked' ? n : rows.length - n) / rows.length : 0 }
  if (fn === 'percent_done') return rows.length ? rows.filter((r) => isDone(r, p)).length / rows.length : 0
  const some = vals.filter((v) => !isEmpty(v)), flat = some.flatMap((v) => (Array.isArray(v) ? v : [v]))
  switch (fn) {
    case 'count_values': return flat.length
    case 'count_unique': return new Set(flat.map(text)).size
    case 'count_empty': return rows.length - some.length
    case 'count_not_empty': return some.length
    case 'percent_empty': return rows.length ? (rows.length - some.length) / rows.length : 0
    case 'percent_not_empty': return rows.length ? some.length / rows.length : 0
  }
  if (!flat.length) return null
  if (fn === 'earliest' || fn === 'latest' || fn === 'date_range') {
    const ds = flat.filter(isDate), a = Math.min(...ds.map((d) => d.start.getTime())), b = Math.max(...ds.map((d) => (d.end ?? d.start).getTime()))
    if (!ds.length) return null
    return fn === 'date_range' ? t('{n} 天', { n: Math.round((b - a) / DAY) }) : mkDate(new Date(fn === 'earliest' ? a : b), false)
  }
  const n = flat.map(num).filter((x) => !Number.isNaN(x)).sort((a, b) => a - b)
  if (!n.length) return null
  const sum = n.reduce((a, b) => a + b, 0), m = n.length >> 1
  switch (fn) {
    case 'sum': return Number(sum.toPrecision(14))
    case 'average': return sum / n.length
    case 'median': return n.length % 2 ? n[m]! : (n[m - 1]! + n[m]!) / 2
    case 'min': return n[0]!
    case 'max': return n.at(-1)!
    case 'range': return n.at(-1)! - n[0]!
  }
  return null
}
export function showCalc(fn: string, v: Val, p: Prop): string {
  if (v === null) return '—'
  if (fn.startsWith('percent')) return formatNumber(v as number, { format: 'percent', decimals: 1 })
  if (typeof v === 'number' && /^(count|checked|unchecked)/.test(fn)) return formatNumber(v, { format: 'comma' })
  if (typeof v === 'number') return formatNumber(fn === 'average' && p.config.decimals === undefined ? Math.round(v * 100) / 100 : v, p.config)
  return showVal(v, p)
}

// ── 视图管线 ─────────────────────────────────────────────
/** 视图里的行：去掉模板 → 快速搜索 → 筛选 → 排序 */
export function viewRows(d: DbState, c: ViewConfig, quick = '', live: { filter?: FilterGroup; sorts?: SortRule[] } = {}): Page[] {
  const q = quick.trim().toLowerCase(), f = live.filter ?? c.filter, props = d.props
  const text = q ? [...props.values()].filter((p) => !p.deleted_at && p.type !== 'button') : []
  const rows = rowsOf(d).filter((r) => !r.is_template && (c.archived || !r.archived_at) && (!f || matches(r, f, props)) && (!q || text.some((p) => display(r, p).toLowerCase().includes(q))))
  return sortRows(rows, live.sorts ?? c.sorts, props)
}
export const isMe = (id: string) => id === session.user?.id
