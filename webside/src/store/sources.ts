/**
 * 合并别的表：一张表除了自己的条目，还能把别的表里的条目放进来一起看。
 * 条目仍然住在原来的表里；这里只把它们「翻译」成本表的列（同名同类型自动对上，也可以手动指定），改动再翻译回去写到原处。
 */
import { computed, type ComputedRef } from 'vue'
import type { Op, Option, Page, Prop, PropType } from '@/types'
import { posSequence } from '@/lib/ids'
import { canReshape, dbRows, dbs, dbState, liveProps, rec, type DbState } from './records'

export interface Source { db: string; /** 手动指定的对应：本表的列 id → 那张表的列 id；空字符串表示不对应 */ map?: Record<string, string> }
const CHOICE: PropType[] = ['select', 'multi_select', 'status']
/** 从条目自己身上算出来的列，不用对应 */
const OWN: PropType[] = ['title', 'formula', 'rollup', 'backlinks', 'button', 'unique_id', 'created_time', 'created_by', 'updated_time', 'updated_by']
const norm = (s: string) => s.trim().toLowerCase()
export const canMap = (p: Prop) => !OWN.includes(p.type)
export const fits = (a: Prop, b: Prop) => a.type === b.type && (a.type !== 'relation' || a.config.database_id === b.config.database_id)

/** 设置里写着的全部，包括暂时在回收站里的：改设置要从它改起，不然恢复之后就合并不回来了 */
export const savedSources = (id: string): Source[] => { const l = rec.get(id)?.settings?.sources; return Array.isArray(l) ? (l as Source[]) : [] }
export const sourcesOf = (id: string): Source[] => savedSources(id).filter((s) => s.db !== id && !rec.get(s.db)?.trashed_at)

interface Pair { cols: Map<string, Prop>; /** 那边的选项 id → 这边的选项 id（名字相同算同一个） */ options: Map<string, Map<string, string>> }
const pairs = new Map<string, ComputedRef<Pair>>(), NONE: Pair = { cols: new Map(), options: new Map() }
/** 本表的每一列对应那张表的哪一列 */
export function pairOf(here: string, there: string): Pair {
  const k = `${here}/${there}`
  let c = pairs.get(k)
  if (!c) pairs.set(k, (c = computed(() => {
    const a = dbs.get(here), b = dbs.get(there), map = sourcesOf(here).find((s) => s.db === there)?.map ?? {}
    if (!a || !b) return NONE
    const theirs = liveProps(b), out: Pair = { cols: new Map(), options: new Map() }, used = new Set<string>()
    const mine = liveProps(a).filter(canMap)
    const take = (p: Prop, x: Prop | undefined) => { if (!x || used.has(x.id) || !fits(p, x)) return; used.add(x.id); out.cols.set(p.id, x) }
    for (const p of mine) if (map[p.id]) take(p, b.props.get(map[p.id]!))
    for (const p of mine) if (map[p.id] === undefined) { const same = b.props.get(p.id); take(p, same && !same.deleted_at ? same : undefined) }
    for (const p of mine) if (map[p.id] === undefined && !out.cols.has(p.id)) take(p, theirs.find((x) => !used.has(x.id) && norm(x.name) === norm(p.name) && fits(p, x)))
    for (const p of mine) {
      const x = out.cols.get(p.id)
      if (!x || !CHOICE.includes(p.type)) continue
      const ours = (p.config.options ?? []) as Option[], ids = new Set(ours.map((o) => o.id)), names = new Map(ours.map((o) => [norm(o.name), o.id])), m = new Map<string, string>()
      // 排在前面的表带来的选项也算，这样两张表里同名的才是同一个（和 mergedProps 补选项的先后一致）
      for (const s of sourcesOf(here)) { if (s.db === there) break; for (const o of (pairOf(here, s.db).cols.get(p.id)?.config.options ?? []) as Option[]) if (!ids.has(o.id) && !names.has(norm(o.name))) { ids.add(o.id); names.set(norm(o.name), o.id) } }
      for (const o of (x.config.options ?? []) as Option[]) { const hit = ids.has(o.id) ? undefined : names.get(norm(o.name)); if (hit) m.set(o.id, hit) }
      out.options.set(p.id, m)
    }
    return out
  })))
  return c.value
}

// ── 手动顺序 ─────────────────────────────────────────────
// 默认自己的条目在前，再按表的先后（排序键前面加 ~表序号）。拖过的条目把位置记在合集的设置里，一条一个键，不动它原来的表。
const AT = 'at:', spotsOf = new WeakMap<object, Map<string, string>>(), NOSPOT = new Map<string, string>()
function spotted(here: string): Map<string, string> {
  const s = rec.get(here)?.settings
  if (!s) return NOSPOT
  let m = spotsOf.get(s)
  if (!m) spotsOf.set(s, (m = new Map(Object.entries(s).filter(([k, v]) => k.startsWith(AT) && typeof v === 'string').map(([k, v]) => [k.slice(AT.length), v as string]))))
  return m
}
const cut = (p: string) => (p[0] === '~' ? [p.slice(0, 3), p.slice(3)] as const : ['', p] as const)
/** 合集里两条之间的 n 个位置。普通的表和 posSequence 一样。 */
export function spots(n: number, lo: string | null, hi: string | null): string[] {
  if (lo === null) { const [tag, b] = hi === null ? ['', null] : cut(hi); return posSequence(n, null, b).map((p) => tag + p) }
  const [tag, a] = cut(lo), [other, b] = hi === null ? ['', null] : cut(hi)
  return posSequence(n, a, other === tag ? b : null).map((p) => tag + p)
}
/** 记下一条在合集里的位置 */
export const spotOp = (here: string, id: string, pos: string): Op => ({ op: 'page.update', id: here, set: { settings: { [AT + id]: pos } } })
/** 把条目放到这些位置：自己的改自己的位置，别处拖来的搬进来，合并进来的记在合集上（能改合集设置的人才行）。 */
export function arrange(here: string, to: [id: string, pos: string][], shape: boolean): Op[] {
  const ops: Op[] = [], set: Record<string, string | null> = {}, had = spotted(here), from = new Set(sourcesOf(here).map((s) => s.db))
  for (const [id, pos] of to) {
    const home = rec.get(id)?.db_id, [tag, bare] = cut(pos), merged = !!home && from.has(home)
    if (home === here) { if (!tag) ops.push({ op: 'page.update', id, set: { position: bare } }) } else if (!merged) ops.push({ op: 'page.move', id, db_id: here, position: bare })
    if (merged || tag) set[AT + id] = pos; else if (had.has(id)) set[AT + id] = null
  }
  if (shape && Object.keys(set).length) ops.push({ op: 'page.update', id: here, set: { settings: set } })
  return ops
}

const seen = new WeakMap<Page, { pair: Pair | null; pos: string; row: Page }>()
/** 自己的条目：拖到合并进来的条目中间去的，位置以合集里记的为准 */
function mine(r: Page, spot: Map<string, string>): Page {
  const pos = spot.get(r.id)
  if (pos === undefined) return r
  const old = seen.get(r)
  if (old?.pair === null && old.pos === pos) return old.row
  const row = Object.freeze({ ...r, position: pos }) as Page
  seen.set(r, { pair: null, pos, row })
  return row
}
/** 把别的表里的一条看成这张表的一条。同一条记录、同样的对应关系只翻译一次。 */
export function asRow(r: Page, here: string): Page {
  if (!r.db_id || r.from) return r
  const l = sourcesOf(here)
  if (!l.length) return r
  if (r.db_id === here) return mine(r, spotted(here))
  const at = l.findIndex((s) => s.db === r.db_id)
  if (at < 0) return r
  return adapt(r, here, tagOf(at), pairOf(here, r.db_id), spotted(here))
}
const tagOf = (at: number) => '~' + String(at).padStart(2, '0')
function adapt(r: Page, here: string, tag: string, pair: Pair, spot: Map<string, string>): Page {
  const old = seen.get(r), pos = spot.get(r.id) ?? tag + r.position
  if (old?.pair === pair && old.pos === pos) return old.row
  const props: Record<string, any> = {}
  for (const [id, x] of pair.cols) {
    let v = r.props?.[x.id]
    if (v === undefined && x.type === 'status') v = x.config.options?.[0]?.id  // 状态没填时算第一个，按它自己那张表的第一个
    if (v === undefined || v === null) continue
    const m = pair.options.get(id)
    props[id] = m?.size ? (Array.isArray(v) ? v.map((i) => m.get(i) ?? i) : m.get(v) ?? v) : v
  }
  const row = Object.freeze({ ...r, db_id: here, from: r.db_id, props, position: pos }) as Page
  seen.set(r, { pair, pos, row })
  return row
}
/** 一张表里看得到的所有条目：自己的，加上合并进来的 */
export function rowsOf(d: DbState): Page[] {
  const l = sourcesOf(d.id), spot = l.length ? spotted(d.id) : NOSPOT, out = spot.size ? dbRows(d).map((r) => mine(r, spot)) : dbRows(d)
  l.forEach((s, at) => {
    const pair = pairOf(d.id, s.db), tag = tagOf(at)
    for (const r of dbRows(dbState(s.db))) if (!r.is_template) out.push(adapt(r, d.id, tag, pair, spot))
  })
  return out
}
/** 合并后的列：选项里补上别的表才有的 */
export function mergedProps(d: DbState): Map<string, Prop> {
  const l = sourcesOf(d.id)
  if (!l.length) return d.props
  const out = new Map(d.props)
  for (const [id, p] of out) {
    if (!CHOICE.includes(p.type) || p.deleted_at) continue
    const list = [...((p.config.options ?? []) as Option[])], names = new Set(list.map((o) => norm(o.name))), ids = new Set(list.map((o) => o.id)), n = list.length
    for (const s of l) for (const o of (pairOf(d.id, s.db).cols.get(id)?.config.options ?? []) as Option[]) if (!ids.has(o.id) && !names.has(norm(o.name))) { list.push(o); ids.add(o.id); names.add(norm(o.name)) }
    if (list.length > n) out.set(id, { ...p, config: { ...p.config, options: list } })
  }
  return out
}
/** 本表没有、来自别的表的选项 */
export const strayOption = (p: Prop, id: string): Option | undefined => {
  for (const s of sourcesOf(p.database_id)) { const o = (pairOf(p.database_id, s.db).cols.get(p.id)?.config.options as Option[] | undefined)?.find((x) => x.id === id); if (o) return o }
}
/** 这一条所在的表没有对应的列，所以写不了 */
export const lacks = (r: Page, p: Prop) => !!r.from && canMap(p) && !!dbs.get(p.database_id)?.props.has(p.id) && !pairOf(p.database_id, r.from).cols.has(p.id)

// ── 写回去 ───────────────────────────────────────────────
/** 没写进去的：那张表没有的列、没权限补上的选项 */
export interface Left { cols: Set<string>; options: Set<string> }
/** 把 here 表的一组值翻译成 there 表的。选项按名字找，那边没有就一起补上；没有权限补的，只跳过这一项。 */
function translate(set: Record<string, any>, here: string, there: string, left: Left): { set: Record<string, any>; ops: Op[] } {
  const out: Record<string, any> = {}, ops: Op[] = [], pair = here === there ? null : pairOf(here, there)
  for (const [k, v] of Object.entries(set)) {
    const p = dbs.get(here)?.props.get(k), x = pair ? pair.cols.get(k) : p
    if (!p && !pair) { out[k] = v; continue }
    if (!p || !x) { if (v !== null && v !== undefined) left.cols.add(p?.name ?? k); continue }
    if (!CHOICE.includes(x.type) || !v) { out[x.id] = v; continue }
    const theirs = (x.config.options ?? []) as Option[]
    const one = (id: string): string | null => {
      if (theirs.some((o) => o.id === id)) return id
      const o = ((p.config.options ?? []) as Option[]).find((y) => y.id === id) ?? strayOption(p, id), hit = o && theirs.find((y) => norm(y.name) === norm(o.name))
      if (hit) return hit.id
      if (o && !canReshape(there)) { left.options.add(o.name); return null }
      if (o) ops.push({ op: 'prop.options', database_id: there, id: x.id, upsert: [{ ...o }] })
      return id
    }
    if (Array.isArray(v)) { const l = [...new Set(v.map(one))].filter((i) => i !== null); if (l.length || !v.length) out[x.id] = l } else { const i = one(v); if (i !== null) out[x.id] = i }
  }
  return { set: out, ops }
}
/** commit 之前：改到合并进来的条目时，换成它自己那张表的列。via 是从哪张表里改的（不同的表里列 id 可能一样，不能靠 id 猜）。 */
export function toHome(op: Op, left: Left): Op[] {
  if (op.op === 'page.create' && op.db_id && (op.via || op.props && sourcesOf(op.db_id).length)) {
    const { via, ...rest } = op, r = translate(op.props ?? {}, via ?? op.db_id, op.db_id, left)
    return [...r.ops, { ...rest, props: r.set }]
  }
  if (op.op !== 'page.props') return [op]
  const { via, ...bare } = op
  op = bare as Op
  const home = rec.get(op.id!)?.db_id, own = home ? dbs.get(home) : undefined
  if (!home || !own) return [op]
  if (via && via !== home && sourcesOf(via).some((s) => s.db === home)) {
    const r = translate(op.set, via, home, left)
    return Object.keys(r.set).length ? [...r.ops, { ...op, set: r.set }] : r.ops
  }
  const keep: Record<string, any> = {}, away = new Map<string, Record<string, any>>(), mix = sourcesOf(home).length > 0
  for (const [k, v] of Object.entries(op.set as Record<string, any>)) {
    let here: string | undefined
    if (own.props.has(k)) { if (mix && CHOICE.includes(own.props.get(k)!.type)) here = home } else here = [...dbs.values()].find((d) => d.props.has(k) && sourcesOf(d.id).some((s) => s.db === home))?.id
    if (here) away.set(here, { ...away.get(here), [k]: v }); else keep[k] = v
  }
  if (!away.size) return [op]
  const ops: Op[] = []
  for (const [here, set] of away) { const r = translate(set, here, home, left); ops.push(...r.ops); Object.assign(keep, r.set) }
  return Object.keys(keep).length ? [...ops, { ...op, set: keep }] : ops
}
/** 那张表里有、这张表没有的列，可以补过来 */
export function extraCols(here: string, there: string): Prop[] {
  const b = dbs.get(there), used = new Set([...pairOf(here, there).cols.values()].map((p) => p.id))
  return b ? liveProps(b).filter((p) => canMap(p) && !used.has(p.id)) : []
}
