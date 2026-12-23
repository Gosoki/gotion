/** 单元格写入：统一把「改值」变成一组事务操作；粘贴、键入、填充都走这里。 */
import { hasTime, parseDate, parseNatural, ymd, type DateValue } from '@/lib/dates'
import { AUTO_COLORS } from '@/lib/colors'
import { parseCoord, parsePlace, placeText } from '@/lib/geo'
import { locale, t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { dbRows, dbs, dbState, isLocked, liveProps, rec, ws } from '@/store/records'
import { asRow, lacks } from '@/store/sources'
import { commit, together } from '@/store/tx'
import { can, pageTitle } from '@/store/workspace'
import type { Op, Option, Page, Prop, PropType } from '@/types'
import { display, options, uniqueId } from './engine'
import { Draft, TOKEN } from './links'

export const READONLY = new Set(['formula', 'rollup', 'created_time', 'created_by', 'updated_time', 'updated_by', 'unique_id', 'button', 'backlinks'])
export const isEditable = (p: Prop) => !READONLY.has(p.type) && !isLocked(p)
/** 能设「列权限」的列类型，和服务端 LIMITABLE 一致 */
export const canLimit = (t: PropType) => t !== 'title' && (!READONLY.has(t) || ['button', 'formula', 'rollup'].includes(t))
export const limitText = (p: Prop) => (p.config.restrict === 'hidden' ? t('其他人看不到') : p.config.restrict ? t('只有能改结构的人能改') : '')
/** r 可以是合并进来的条目，也可以是它的原始记录：都按 p 所在的表来看 */
export const rawOf = (r: Page, p: Prop): any => (p.type === 'title' ? r.title : asRow(r, p.database_id).props?.[p.id])

export const setOp = (id: string, p: Prop, v: any): Op => (p.type === 'title' ? { op: 'page.update', id, set: { title: String(v ?? '') } } : { op: 'page.props', id, via: p.database_id, set: { [p.id]: blank(v) ? null : v } })
const blank = (v: any) => v === undefined || v === null || v === '' || v === false || (Array.isArray(v) && !v.length)
export function setValue(ids: string | string[], p: Prop, v: any) {
  const list = (Array.isArray(ids) ? ids : [ids]).filter((id) => { const r = rec.get(id); return r && JSON.stringify(rawOf(r, p) ?? null) !== JSON.stringify(blank(v) ? (p.type === 'title' ? '' : null) : v) })
  if (list.length) void commit(list.map((id) => setOp(id, p, v)), { label: t('编辑「{name}」', { name: p.name }) })
}
/** 这一行的链接放哪：已有的「自由链接」列，没有就新建一列。返回 null 表示没权限加列。 */
export function linkColumn(dbId: string): Prop | 'new' | null {
  const hit = liveProps(dbState(dbId)).find((x) => x.type === 'page_ref' && x.config.limit !== 1 && !isLocked(x))
  return hit ?? (can(dbId, 'edit') && !rec.get(dbId)?.settings?.locked ? 'new' : null)
}
/** 在放不了链接的格子（标签）里挑了一个链接：记到链接列。返回列名。 */
export function linkRow(rowId: string, dbId: string, target: string): string {
  return together(t('添加链接'), () => {
    let p = linkColumn(dbId)
    // 合并进来的条目，自己的表没有对应的链接列：记到它自己那张表的链接列
    const row = asRow(rec.get(rowId)!, dbId)
    if (row.from && (!p || p === 'new' || lacks(row, p))) p = linkColumn(dbId = row.from)
    if (!p) return ''
    if (p === 'new') {
      const id = shortId(), list = liveProps(dbState(dbId)), have = new Set(list.map((x) => x.name))
      let name = t('自由链接')
      for (let i = 1; have.has(name); i++) name = `${t('自由链接')} ${i}`
      void commit({ op: 'prop.create', database_id: dbId, id, name, type: 'page_ref', config: {}, position: posBetween(list.at(-1)?.position, null) })
      p = dbState(dbId).props.get(id)!
    }
    const old = (rawOf(rec.get(rowId)!, p) as string[] | undefined) ?? []
    if (!old.includes(target)) setValue(rowId, p, [...old, target])
    return p.name
  })
}
/** 同一行多个属性一次写入 */
export function setMany(changes: { id: string; p: Prop; v: any }[], extra: Op[] = [], label = t('编辑单元格')) {
  const by = new Map<string, Record<string, any>>(), titles: Op[] = [], via = changes.find((c) => c.p.type !== 'title')?.p.database_id
  for (const c of changes) if (c.p.type === 'title') titles.push(setOp(c.id, c.p, c.v)); else by.set(c.id, { ...by.get(c.id), [c.p.id]: blank(c.v) ? null : c.v })
  const ops = [...extra, ...titles, ...[...by].map(([id, set]) => ({ op: 'page.props', id, via, set }))]
  if (ops.length) void commit(ops, { label })
}

export const newOption = (p: Prop, name: string, used = options(p).length): Option => ({ id: shortId(), name: name.trim().slice(0, 100), color: AUTO_COLORS[used % AUTO_COLORS.length]!, ...(p.type === 'status' ? { group: 'todo' as const } : {}) })
/** 把选项改成 list 的样子。只提交真正变了的部分：别人同时新建的选项不会被整表覆盖掉。 */
export function optionsOp(p: Prop, list: Option[]): Op[] {
  // p 里可能补进了别的表才有的选项：没改动就不搬过来，删除和排序也只管自己的
  const old = new Map(options(p).map((o) => [o.id, o])), now = new Set(list.map((o) => o.id)), live = dbs.get(p.database_id)?.props.get(p.id), own = new Set(options(live ?? p).map((o) => o.id))
  const upsert = list.filter((o) => JSON.stringify(o) !== JSON.stringify(old.get(o.id))), remove = [...old.keys()].filter((i) => !now.has(i) && own.has(i))
  const order = [...old.keys()].filter((i) => now.has(i)).join() === list.filter((o) => old.has(o.id)).map((o) => o.id).join() ? undefined : list.map((o) => o.id).filter((i) => own.has(i) || upsert.some((o) => o.id === i))
  return upsert.length || remove.length || order ? [{ op: 'prop.options', database_id: p.database_id, id: p.id, ...(upsert.length ? { upsert } : {}), ...(remove.length ? { remove } : {}), ...(order ? { order } : {}) }] : []
}

/** 收集一次批量写入中新出现的选项，合并成每列一条更新 */
export class Pool {
  private added = new Map<string, { p: Prop; list: Option[] }>()
  id(p: Prop, name: string): string {
    const s = name.trim(), hit = [...options(p), ...(this.added.get(p.id)?.list ?? [])].find((o) => o.name.toLowerCase() === s.toLowerCase())
    if (hit) return hit.id
    const e = this.added.get(p.id) ?? { p, list: [] }, o = newOption(p, s, options(p).length + e.list.length)
    e.list.push(o)
    this.added.set(p.id, e)
    return o.id
  }
  ops(): Op[] { return [...this.added.values()].flatMap(({ p, list }) => optionsOp(p, [...options(p), ...list])) }
}
export function parseNumber(s: string): number | null {
  const y = s.replace(/[０-９．－％]/g, (c) => String.fromCharCode(c.charCodeAt(0) - 0xfee0)).replace(/[¥￥$€£₩円元]/g, '').trim(), pct = y.endsWith('%')
  // 算式：=12*3。不写等号的只认加和乘，「2026-12-24」「090-1234」「1/2」不是要算
  if (/^=/.test(y) || /^[\d.\s]+(?:[+*][\d.\s]+)+$/.test(y)) { const v = arith(y.replace(/^=|[,，\s]/g, '')); if (v !== null) return v }
  const z = y.replace(/%$/, '').trim().replace(/^([+-])\s+/, '$1')
  // 逗号、空格只认千分位：「1,2」「123 4567」不是一个数
  if (!z || !/^[+-]?(?:\d+|\d{1,3}(?:[,，\s]\d{3})+)?(?:\.\d*)?(?:e[+-]?\d+)?$/i.test(z)) return null
  const n = Number(z.replace(/[,，\s]/g, '') || NaN)
  return Number.isFinite(n) ? (pct ? Number((n / 100).toPrecision(14)) : n) : null
}
function arith(s: string): number | null {
  let i = 0
  const atom = (): number => { if (s[i] === '-') { i++; return -atom() } if (s[i] === '+') { i++; return atom() } if (s[i] === '(') { i++; const v = sum(); if (s[i++] !== ')') return NaN; return v } const m = /^\d*\.?\d+|^\d+\.?/.exec(s.slice(i)); if (!m) return NaN; i += m[0].length; return Number(m[0]) }
  const mul = (): number => { let v = atom(); while (s[i] === '*' || s[i] === '/') { const o = s[i++], r = atom(); v = o === '*' ? v * r : v / r } return v }
  const sum = (): number => { let v = mul(); while (s[i] === '+' || s[i] === '-') { const o = s[i++], r = mul(); v = o === '+' ? v + r : v - r } return v }
  const v = sum()
  return i === s.length && Number.isFinite(v) ? Number(v.toPrecision(14)) : null
}
/** 直接往新一列里写东西时，从内容猜类型；拿不准就是文本。猜出来的带 auto 标记：以后写进不合类型的内容，整列自动退回文本，不拦人。 */
export function guess(vals: string[]): { type: PropType; config: Record<string, any> } {
  const l = vals.map((x) => x.trim()).filter(Boolean), all = (re: RegExp) => l.length > 0 && l.every((x) => re.test(x)), auto = { auto: true }
  if (all(/^[¥￥$€£]?\s?-?(\d{1,3}(,\d{3})+|\d{1,15})(\.\d+)?\s?%?$/) && !l.some((x) => /^-?0\d/.test(x))) {
    const cur = { '$': 'USD', '€': 'EUR', '£': 'GBP', '¥': locale.value === 'ja' ? 'JPY' : 'CNY', '￥': locale.value === 'ja' ? 'JPY' : 'CNY' }[l[0]![0]!]
    return { type: 'number', config: { ...auto, ...(cur ? { format: cur } : l.every((x) => x.endsWith('%')) ? { format: 'percent' } : l.some((x) => x.includes(',')) ? { format: 'comma' } : {}) } }
  }
  if (all(/^\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?(\s+\d{1,2}:\d\d)?$/) || all(/^\d{1,2}月\d{1,2}日$/)) return { type: 'date', config: auto }
  // 大半带坐标就算地点：其余的会当成「还没定位的地名」，文字不丢
  if (l.length && l.filter((x) => parseCoord(x) && (/^https?:/.test(x) || /\.\d{3,}/.test(x))).length * 2 >= l.length) return { type: 'place', config: {} }
  if (all(/^https?:\/\/\S+$/)) return { type: 'url', config: {} }
  if (all(/^[^\s@]+@[^\s@]+\.[^\s@]+$/)) return { type: 'email', config: {} }
  if (all(/^(\[\[[0-9a-f]{32}\]\][\s,，、;；]*)+$/)) return { type: 'page_ref', config: {} }
  return { type: 'text', config: {} }
}
/** 文本 → 属性值。undefined 表示识别不了，保留原值不动。 */
export function fromText(p: Prop, s: string, pool: Pool): any {
  const x = s.trim(), split = () => x.split(/[,，、;；\n]/).map((v) => v.trim()).filter(Boolean)
  if (p.type === 'title') return s
  if (p.type === 'text') return new Draft().close(s)
  if (!x) return null
  switch (p.type) {
    case 'number': return parseNumber(x) ?? undefined
    case 'checkbox': return /^(true|yes|y|1|✓|✔|是|はい|x|on|done|完成)$/i.test(x)
    case 'select': case 'status': return pool.id(p, x)
    case 'multi_select': return [...new Set(split().map((v) => pool.id(p, v)))]
    case 'date': {
      const [a, b] = x.split(/\s*(?:→|~|～|至)\s*/), d = parseNatural(a!) ?? (/^\d{4}-\d\d-\d\d(T|$)/.test(a!) ? { start: a! } : null)
      if (!d) { const f = new Date(x); return Number.isNaN(f.getTime()) || !/\d{4}/.test(x) ? undefined : { start: ymd(f) } }
      const e = b ? parseNatural(b) : null
      return e ? { ...d, end: e.start } : d
    }
    case 'person': { const l = split().map((v) => ws.members.find((m) => m.name.toLowerCase() === v.toLowerCase() || m.email.toLowerCase() === v.toLowerCase())?.id).filter(Boolean); return l.length ? l : undefined }
    case 'relation': case 'page_ref': {
      const ids = [...new Draft().close(x).matchAll(TOKEN)].map((m) => m[1]!)
      if (ids.length) return ids
      const d = dbs.get(p.config.database_id), pool2 = p.type === 'relation' ? (d ? dbRows(d) : []) : [...rec.values()].filter((r) => !r.trashed_at)
      const l = split().map((v) => pool2.find((r) => pageTitle(r).toLowerCase() === v.toLowerCase())?.id).filter(Boolean)
      return l.length ? (p.config.limit === 1 ? l.slice(0, 1) : l) : undefined
    }
    case 'files': return /^(https?:|\/api\/files\/)/.test(x) ? x.split(/\s+/).map((url) => ({ name: decodeURIComponent(url.split('/').pop() || url), url })) : undefined
    case 'place': return parsePlace(x)
    case 'url': case 'email': case 'phone': return x
  }
  return undefined
}
export const toText = (r: Page, p: Prop): string => {
  if (p.type === 'checkbox') return r.props?.[p.id] ? 'true' : 'false'
  if (p.type === 'number') return String(r.props?.[p.id] ?? '')
  if (p.type === 'date') { const v = r.props?.[p.id] as DateValue | undefined, f = (s: string) => (hasTime(s) ? `${ymd(parseDate(s))} ${parseDate(s).toTimeString().slice(0, 5)}` : s); return v ? f(v.start) + (v.end ? ' → ' + f(v.end) : '') : '' }
  if (p.type === 'files') return ((r.props?.[p.id] ?? []) as { url: string }[]).map((f) => f.url).join(' ')
  if (p.type === 'unique_id') return uniqueId(r, p)
  if (p.type === 'place') return placeText(r.props?.[p.id])
  return display(r, p)
}
/** 复制单元格时带上原始值：同类型列之间粘贴不丢信息（选项颜色、人员、提醒…） */
export interface Clip { rows: { t: string; type: string; prop: string; db: string; v: any }[][] }
export function fromClip(c: Clip['rows'][number][number], p: Prop, pool: Pool): any {
  if (c.db === p.database_id && c.prop === p.id) return c.v
  if (c.type === p.type && !['select', 'multi_select', 'status', 'relation'].includes(p.type)) return c.v
  // 链接按对方的编号贴，不按名字找：重名时会接到别人身上
  if (Array.isArray(c.v) && ['relation', 'page_ref'].includes(c.type) && ['relation', 'page_ref'].includes(p.type)) {
    const ids = (c.v as string[]).filter((i) => rec.has(i) && (p.type === 'page_ref' || rec.get(i)!.db_id === p.config.database_id))
    if (ids.length) return p.config.limit === 1 ? ids.slice(0, 1) : ids
  }
  // 选项逐个对，不拆开文字再认：名字里可能就有逗号
  const from = dbs.get(c.db)?.props.get(c.prop)
  if (Array.isArray(c.v) && from?.type === 'multi_select' && p.type === 'multi_select') return [...new Set((c.v as string[]).map((i) => options(from).find((o) => o.id === i)?.name).filter((x): x is string => !!x).map((x) => pool.id(p, x)))]
  return fromText(p, c.t, pool)
}
/** 填充柄：两个以上的数字 / 日期按等差延续，其余循环重复 */
export function series(vals: any[], n: number): any[] {
  if (vals.length > 1 && vals.every((v) => typeof v === 'number')) { const d = vals[1] - vals[0]; if (vals.every((v, i) => !i || Math.abs(v - vals[i - 1] - d) < 1e-9)) return Array.from({ length: n }, (_, i) => Number((vals[vals.length - 1] + d * (i + 1)).toPrecision(14))) }
  if (vals.length > 1 && vals.every((v) => v?.start && !hasTime(v.start) && !v.end)) {
    const x = vals.map((v) => parseDate(v.start).getTime()), d = Math.round((x[1]! - x[0]!) / 864e5)
    if (x.every((n, i) => !i || Math.round((n! - x[i - 1]!) / 864e5) === d)) return Array.from({ length: n }, (_, i) => { const b = parseDate(vals.at(-1).start); return { start: ymd(new Date(b.getFullYear(), b.getMonth(), b.getDate() + d * (i + 1))) } })
  }
  return Array.from({ length: n }, (_, i) => vals[i % vals.length])
}
