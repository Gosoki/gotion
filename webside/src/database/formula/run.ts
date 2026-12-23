/** 公式求值。运行时动态类型；日期统一用 FDate，页面和人员是带标记的对象。 */
import { addDays, addMonths, fmt, hm, parseDate as pd, startOfWeek } from '@/lib/dates'
import { FormulaError, parse, type Node } from './lang'

export interface FDate { $: 'date'; start: Date; time: boolean; end?: Date }
export interface FPage { $: 'page'; id: string; title: string }
export interface FPerson { $: 'person'; id: string; name: string; email: string }
export interface FStyled { $: 'styled'; text: string; marks: string[]; href?: string }
export type Val = number | string | boolean | null | FDate | FPage | FPerson | FStyled | Val[]

export interface Env {
  prop: (idOrName: string, page?: FPage) => Val
  now: () => Date
  weekStart: number
  id: () => string
  /** 条目所在的表 */
  table: (page?: FPage) => Val
}
type Scope = { env: Env; vars: Record<string, Val>; steps: { n: number } }
const isO = (v: Val, t: string): boolean => !!v && typeof v === 'object' && !Array.isArray(v) && v.$ === t
export const isDate = (v: Val): v is FDate => isO(v, 'date')
export const mkDate = (start: Date, time = true, end?: Date): FDate => ({ $: 'date', start, time, ...(end ? { end } : {}) })
export const toDate = (v: { start: string; end?: string } | null | undefined): FDate | null => (v?.start ? mkDate(pd(v.start), v.start.includes('T'), v.end ? pd(v.end) : undefined) : null)
export const isEmpty = (v: Val): boolean => v === null || v === undefined || v === '' || (Array.isArray(v) && !v.length) || (isO(v, 'styled') && !(v as FStyled).text)

export function text(v: Val): string {
  if (v === null || v === undefined) return ''
  if (typeof v === 'number') return Number.isFinite(v) ? String(Number(v.toPrecision(14))) : ''
  if (typeof v === 'boolean') return v ? 'true' : 'false'
  if (typeof v === 'string') return v
  if (Array.isArray(v)) return v.map(text).join(', ')
  if (v.$ === 'date') { const f = (d: Date) => fmt(d, { year: 'numeric', month: 'short', day: 'numeric' }) + (v.time ? ' ' + hm(d) : ''); return f(v.start) + (v.end ? ' → ' + f(v.end) : '') }
  if (v.$ === 'page') return v.title
  if (v.$ === 'person') return v.name
  return v.text
}
export function num(v: Val): number {
  if (typeof v === 'number') return v
  if (typeof v === 'boolean') return v ? 1 : 0
  if (isDate(v)) return v.start.getTime()
  if (v === null) return 0
  const n = Number(text(v).replace(/[,\s]/g, ''))
  return Number.isNaN(n) ? NaN : n
}
export const truthy = (v: Val): boolean => (typeof v === 'boolean' ? v : typeof v === 'number' ? v !== 0 : !isEmpty(v))
const list = (v: Val): Val[] => (Array.isArray(v) ? v : isEmpty(v) ? [] : [v])
const flat = (a: Val[]): Val[] => a.flatMap((x) => (Array.isArray(x) ? flat(x) : [x]))
const nums = (a: Val[]) => flat(a).filter((x) => !isEmpty(x)).map(num).filter((x) => !Number.isNaN(x))
export function compare(a: Val, b: Val): number {
  if (isEmpty(a) || isEmpty(b)) return isEmpty(a) ? (isEmpty(b) ? 0 : 1) : -1
  if (typeof a === 'string' || typeof b === 'string' || isO(a, 'page') || isO(a, 'person') || isO(a, 'styled')) return text(a).localeCompare(text(b), undefined, { numeric: true })
  if (Array.isArray(a) || Array.isArray(b)) return text(a).localeCompare(text(b), undefined, { numeric: true })
  return num(a) - num(b)
}
export function equal(a: Val, b: Val): boolean {
  if (isEmpty(a) && isEmpty(b)) return true
  if (Array.isArray(a) && Array.isArray(b)) return a.length === b.length && a.every((x, i) => equal(x, b[i]!))
  if (isDate(a) && isDate(b)) return a.start.getTime() === b.start.getTime() && (a.end?.getTime() ?? 0) === (b.end?.getTime() ?? 0)
  if ((isO(a, 'page') && isO(b, 'page')) || (isO(a, 'person') && isO(b, 'person'))) return (a as FPage).id === (b as FPage).id
  if (typeof a === 'number' || typeof b === 'number' || typeof a === 'boolean' || typeof b === 'boolean') return typeof a === typeof b && a === b
  return text(a) === text(b)
}
const UNIT: Record<string, string> = { year: 'years', quarter: 'quarters', month: 'months', week: 'weeks', day: 'days', hour: 'hours', minute: 'minutes', second: 'seconds', y: 'years', d: 'days', w: 'weeks', h: 'hours' }
function shift(d: Date, n: number, unit: string): Date {
  const u = UNIT[unit] ?? unit
  if (u === 'years') return withTime(addMonths(d, Math.trunc(n) * 12), d)
  if (u === 'quarters') return withTime(addMonths(d, Math.trunc(n) * 3), d)
  if (u === 'months') return withTime(addMonths(d, Math.trunc(n)), d)
  if (u === 'weeks') return addDays(d, Math.trunc(n) * 7)
  if (u === 'days') return addDays(d, Math.trunc(n))
  const ms = { hours: 3600e3, minutes: 60e3, seconds: 1e3 }[u]
  if (!ms) throw new FormulaError(`bad_unit:${unit}`)
  return new Date(d.getTime() + n * ms)
}
const withTime = (x: Date, d: Date) => { x.setHours(d.getHours(), d.getMinutes(), d.getSeconds()); return x }
function between(a: Date, b: Date, unit: string): number {
  const u = UNIT[unit] ?? unit, ms = a.getTime() - b.getTime()
  if (u === 'years' || u === 'quarters' || u === 'months') {
    let m = (a.getFullYear() - b.getFullYear()) * 12 + a.getMonth() - b.getMonth()
    const back = withTime(addMonths(b, m), b)
    if (m > 0 && back > a) m--
    if (m < 0 && back < a) m++
    return Math.trunc(m / ({ years: 12, quarters: 3, months: 1 } as Record<string, number>)[u]!)
  }
  const per = { weeks: 604800e3, days: 86400e3, hours: 3600e3, minutes: 60e3, seconds: 1e3 }[u]
  if (!per) throw new FormulaError(`bad_unit:${unit}`)
  // 跨夏令时按日历天数算，不会少一天
  if (u === 'days' || u === 'weeks') { const dd = (Date.UTC(a.getFullYear(), a.getMonth(), a.getDate(), a.getHours(), a.getMinutes(), a.getSeconds()) - Date.UTC(b.getFullYear(), b.getMonth(), b.getDate(), b.getHours(), b.getMinutes(), b.getSeconds())) / per; return Math.trunc(dd) }
  return Math.trunc(ms / per)
}
/** Moment / Notion 风格的日期格式：YYYY-MM-DD HH:mm、MMM D, dddd… */
export function formatPattern(d: Date, f: string): string {
  const p2 = (n: number) => String(n).padStart(2, '0'), h12 = d.getHours() % 12 || 12
  return f.replace(/\[([^\]]*)\]|YYYY|YY|Q|MMMM|MMM|MM|M|DD|Do|D|dddd|ddd|dd|HH|H|hh|h|mm|m|ss|s|A|a|W/g, (k, lit) => lit !== undefined ? lit : (({
    YYYY: () => String(d.getFullYear()), YY: () => p2(d.getFullYear() % 100), Q: () => String(Math.floor(d.getMonth() / 3) + 1), MMMM: () => fmt(d, { month: 'long' }), MMM: () => fmt(d, { month: 'short' }), MM: () => p2(d.getMonth() + 1), M: () => String(d.getMonth() + 1),
    DD: () => p2(d.getDate()), Do: () => String(d.getDate()), D: () => String(d.getDate()), dddd: () => fmt(d, { weekday: 'long' }), ddd: () => fmt(d, { weekday: 'short' }), dd: () => fmt(d, { weekday: 'narrow' }), HH: () => p2(d.getHours()), H: () => String(d.getHours()), hh: () => p2(h12), h: () => String(h12),
    mm: () => p2(d.getMinutes()), m: () => String(d.getMinutes()), ss: () => p2(d.getSeconds()), s: () => String(d.getSeconds()), A: () => (d.getHours() < 12 ? 'AM' : 'PM'), a: () => (d.getHours() < 12 ? 'am' : 'pm'), W: () => String(week(d)),
  } as Record<string, () => string>)[k]?.() ?? k))
}
export function week(d: Date): number { const x = new Date(Date.UTC(d.getFullYear(), d.getMonth(), d.getDate())), day = x.getUTCDay() || 7; x.setUTCDate(x.getUTCDate() + 4 - day); return Math.ceil(((x.getTime() - Date.UTC(x.getUTCFullYear(), 0, 1)) / 86400e3 + 1) / 7) }

const D = (v: Val): Date => { if (isDate(v)) return v.start; const s = text(v), x = s ? pd(s) : null; if (!x || Number.isNaN(x.getTime())) throw new FormulaError('need_date'); return x }
const rx = (s: string, f = '') => { if (s.length > 500) throw new FormulaError('bad_regex'); try { return new RegExp(s, f) } catch { throw new FormulaError('bad_regex') } }
const r = (f: (...a: number[]) => number) => (a: Val[]) => { const v = f(...a.map(num)); return Number.isFinite(v) ? v : null }
const dateFn = (f: (d: Date) => Val) => (a: Val[]) => (isEmpty(a[0]!) ? null : f(D(a[0]!)))

/** 立即求值的函数：参数先算好 */
const FN: Record<string, (a: Val[], s: Scope) => Val> = {
  empty: (a) => isEmpty(a[0] ?? null) || a[0] === 0 || a[0] === false, not: (a) => !truthy(a[0]!), equal: (a) => equal(a[0]!, a[1]!), unequal: (a) => !equal(a[0]!, a[1]!),
  larger: (a) => compare(a[0]!, a[1]!) > 0, smaller: (a) => compare(a[0]!, a[1]!) < 0, largerEq: (a) => compare(a[0]!, a[1]!) >= 0, smallerEq: (a) => compare(a[0]!, a[1]!) <= 0,
  add: (a) => a.slice(1).reduce((x, y) => plus(x, y), a[0]!), subtract: r((x, y) => x! - y!), multiply: r((...x) => x.reduce((p, q) => p * q, 1)), divide: r((x, y) => x! / y!), mod: r((x, y) => x! % y!), pow: r((x, y) => x! ** y!), unaryMinus: r((x) => -x!),
  sqrt: r((x) => Math.sqrt(x!)), cbrt: r((x) => Math.cbrt(x!)), abs: r((x) => Math.abs(x!)), ceil: r((x) => Math.ceil(x!)), floor: r((x) => Math.floor(x!)), exp: r((x) => Math.exp(x!)), ln: r((x) => Math.log(x!)), log10: r((x) => Math.log10(x!)), log2: r((x) => Math.log2(x!)), sign: r((x) => Math.sign(x!)),
  round: (a) => { const n = num(a[0]!), d = a[1] === undefined ? 0 : num(a[1]); const k = 10 ** d; return Number.isFinite(n) ? Math.round((n + Number.EPSILON * Math.sign(n)) * k) / k : null },
  min: (a) => { const n = nums(a); return n.length ? Math.min(...n) : null }, max: (a) => { const n = nums(a); return n.length ? Math.max(...n) : null }, sum: (a) => nums(a).reduce((x, y) => x + y, 0), mean: (a) => { const n = nums(a); return n.length ? n.reduce((x, y) => x + y, 0) / n.length : null },
  median: (a) => { const n = nums(a).sort((x, y) => x - y), m = n.length >> 1; return n.length ? (n.length % 2 ? n[m]! : (n[m - 1]! + n[m]!) / 2) : null }, pi: () => Math.PI, e: () => Math.E, toNumber: (a) => { const n = num(a[0]!); return isEmpty(a[0]!) || Number.isNaN(n) ? null : n },
  substring: (a) => [...text(a[0]!)].slice(num(a[1]!), a[2] === undefined ? undefined : num(a[2])).join(''), contains: (a) => (Array.isArray(a[0]) ? a[0].some((x) => equal(x, a[1]!)) : text(a[0]!).toLowerCase().includes(text(a[1]!).toLowerCase())),
  test: (a) => rx(text(a[1]!)).test(text(a[0]!)), match: (a) => text(a[0]!).match(rx(text(a[1]!), 'g')) ?? [], replace: (a) => text(a[0]!).replace(rx(text(a[1]!)), text(a[2]!)), replaceAll: (a) => text(a[0]!).replace(rx(text(a[1]!), 'g'), text(a[2]!)),
  lower: (a) => text(a[0]!).toLowerCase(), upper: (a) => text(a[0]!).toUpperCase(), trim: (a) => text(a[0]!).trim(), repeat: (a) => text(a[0]!).repeat(Math.max(0, Math.min(1000, num(a[1]!)))), padStart: (a) => text(a[0]!).padStart(Math.min(1000, num(a[1]!)), text(a[2] ?? ' ')), padEnd: (a) => text(a[0]!).padEnd(Math.min(1000, num(a[1]!)), text(a[2] ?? ' ')),
  split: (a) => text(a[0]!).split(text(a[1] ?? ',')), join: (a) => list(a[0]!).map(text).join(text(a[1] ?? ', ')), format: (a) => text(a[0]!),
  formatNumber: (a) => { const n = num(a[0]!); if (!Number.isFinite(n)) return ''; const s = text(a[1] ?? ''), d = a[2] === undefined ? undefined : num(a[2]); return new Intl.NumberFormat(undefined, /^[A-Za-z]{3}$/.test(s) ? { style: 'currency', currency: s.toUpperCase(), minimumFractionDigits: d, maximumFractionDigits: d } : s === 'percent' ? { style: 'percent', maximumFractionDigits: d ?? 2 } : { minimumFractionDigits: d, maximumFractionDigits: d ?? 10 }).format(n) },
  concat: (a) => (a.some(Array.isArray) ? a.flatMap(list) : a.map(text).join('')), length: (a) => (Array.isArray(a[0]) ? a[0].length : [...text(a[0]!)].length),
  link: (a) => ({ $: 'styled', text: text(a[0]!), marks: [], href: /^(https?:|mailto:|tel:)/i.test(text(a[1]!)) ? text(a[1]!) : undefined }), style: (a) => ({ $: 'styled', text: text(a[0]!), marks: [...(isO(a[0]!, 'styled') ? (a[0] as FStyled).marks : []), ...a.slice(1).map(text)] }), unstyle: (a) => text(a[0]!),
  now: (_, s) => mkDate(s.env.now()), today: (_, s) => { const d = s.env.now(); return mkDate(new Date(d.getFullYear(), d.getMonth(), d.getDate()), false) },
  minute: dateFn((d) => d.getMinutes()), hour: dateFn((d) => d.getHours()), day: dateFn((d) => d.getDay() || 7), date: dateFn((d) => d.getDate()), week: dateFn(week), month: dateFn((d) => d.getMonth() + 1), year: dateFn((d) => d.getFullYear()), timestamp: dateFn((d) => d.getTime()), fromTimestamp: (a) => mkDate(new Date(num(a[0]!))),
  dateAdd: (a) => (isEmpty(a[0]!) ? null : { ...asDate(a[0]!), start: shift(D(a[0]!), num(a[1]!), text(a[2] ?? 'days')), ...(isDate(a[0]!) && a[0].end ? { end: shift(a[0].end, num(a[1]!), text(a[2] ?? 'days')) } : {}) }), dateSubtract: (a, s) => FN.dateAdd!([a[0]!, -num(a[1]!), a[2] ?? 'days'], s),
  dateBetween: (a) => (isEmpty(a[0]!) || isEmpty(a[1]!) ? null : between(D(a[0]!), D(a[1]!), text(a[2] ?? 'days'))), dateRange: (a) => mkDate(D(a[0]!), asDate(a[0]!).time, D(a[1]!)), dateStart: (a) => (isEmpty(a[0]!) ? null : mkDate(D(a[0]!), asDate(a[0]!).time)), dateEnd: (a) => (isEmpty(a[0]!) ? null : mkDate((a[0] as FDate).end ?? D(a[0]!), asDate(a[0]!).time)),
  formatDate: (a) => (isEmpty(a[0]!) ? '' : formatPattern(D(a[0]!), text(a[1] ?? 'YYYY-MM-DD'))), parseDate: (a) => { const s = text(a[0]!), d = pd(s); return s && !Number.isNaN(d.getTime()) ? mkDate(d, s.includes('T')) : null }, startOfWeek: (a, s) => (isEmpty(a[0]!) ? null : mkDate(startOfWeek(D(a[0]!), s.env.weekStart), false)),
  at: (a) => list(a[0]!).at(num(a[1]!)) ?? null, first: (a) => list(a[0]!)[0] ?? null, last: (a) => list(a[0]!).at(-1) ?? null, slice: (a) => list(a[0]!).slice(num(a[1]!), a[2] === undefined ? undefined : num(a[2])), reverse: (a) => [...list(a[0]!)].reverse(), includes: (a) => list(a[0]!).some((x) => equal(x, a[1]!)),
  unique: (a) => { const o: Val[] = []; for (const x of list(a[0]!)) if (!o.some((y) => equal(x, y))) o.push(x); return o }, flat: (a) => flat(list(a[0]!)), count: (a) => list(a[0]!).filter((x) => !isEmpty(x)).length, id: (a, s) => (isO(a[0] ?? null, 'page') ? (a[0] as FPage).id : s.env.id()), table: (a, s) => s.env.table(isO(a[0] ?? null, 'page') ? (a[0] as FPage) : undefined),
  name: (a) => (Array.isArray(a[0]) ? a[0].map(text) : text(a[0]!)), email: (a) => { const f = (v: Val) => (isO(v, 'person') ? (v as FPerson).email : ''); return Array.isArray(a[0]) ? a[0].map(f) : f(a[0]!) },
}
FN.average = FN.mean!
FN.notEmpty = (a, s) => !FN.empty!(a, s)
const asDate = (v: Val): FDate => (isDate(v) ? v : mkDate(D(v), text(v).includes('T')))
function plus(a: Val, b: Val): Val { if (typeof a === 'string' || typeof b === 'string' || Array.isArray(a) || Array.isArray(b) || isO(a, 'styled') || isO(b, 'styled') || isO(a, 'page') || isDate(a) || isDate(b)) return text(a) + text(b); return num(a) + num(b) }

/** 惰性函数：只算需要的分支，或把参数当成对每一项执行的表达式 */
const LAZY: Record<string, (n: Node[], s: Scope) => Val> = {
  if: (n, s) => (truthy(ev(n[0]!, s)) ? ev(n[1]!, s) : n[2] ? ev(n[2], s) : null),
  ifs: (n, s) => { for (let i = 0; i + 1 < n.length; i += 2) if (truthy(ev(n[i]!, s))) return ev(n[i + 1]!, s); return n.length % 2 ? ev(n.at(-1)!, s) : null },
  and: (n, s) => n.every((x) => truthy(ev(x, s))), or: (n, s) => n.some((x) => truthy(ev(x, s))),
  let: (n, s) => { if (n[0]?.k !== 'id') throw new FormulaError('need_name'); return ev(n[2]!, { ...s, vars: { ...s.vars, [n[0].n]: ev(n[1]!, s) } }) },
  lets: (n, s) => { let sc = s; for (let i = 0; i + 2 < n.length; i += 2) { const x = n[i]!; if (x.k !== 'id') throw new FormulaError('need_name'); sc = { ...sc, vars: { ...sc.vars, [x.n]: ev(n[i + 1]!, sc) } } } return ev(n.at(-1)!, sc) },
  map: (n, s) => each(n, s, (l, f) => l.map(f)), filter: (n, s) => each(n, s, (l, f) => l.filter((x, i) => truthy(f(x, i)))), some: (n, s) => each(n, s, (l, f) => l.some((x, i) => truthy(f(x, i)))), every: (n, s) => each(n, s, (l, f) => l.every((x, i) => truthy(f(x, i)))),
  find: (n, s) => each(n, s, (l, f) => l.find((x, i) => truthy(f(x, i))) ?? null), findIndex: (n, s) => each(n, s, (l, f) => l.findIndex((x, i) => truthy(f(x, i)))),
  sort: (n, s) => (n[1] ? each(n, s, (l, f) => l.map((x, i) => [x, f(x, i)] as const).sort((a, b) => compare(a[1], b[1])).map((x) => x[0])) : [...list(ev(n[0]!, s))].sort(compare)),
  prop: (n, s) => { const dot = n.length === 2, k = ev(n[dot ? 1 : 0]!, s); if (!dot) return s.env.prop(text(k)); const o = ev(n[0]!, s); if (Array.isArray(o)) return flat(o.map((x) => (isO(x, 'page') ? s.env.prop(text(k), x as FPage) : null))); return isO(o, 'page') ? s.env.prop(text(k), o as FPage) : null },
}
const each = <T>(n: Node[], s: Scope, f: (l: Val[], g: (x: Val, i: number) => Val) => T): T => f(list(ev(n[0]!, s)), (x, i) => ev(n[1]!, { ...s, vars: { ...s.vars, current: x, index: i } }))
export const FUNCTIONS = [...new Set([...Object.keys(LAZY), ...Object.keys(FN)])].filter((x) => !['larger', 'smaller', 'largerEq', 'smallerEq', 'unaryMinus'].includes(x))

function ev(n: Node, s: Scope): Val {
  if (++s.steps.n > 200_000) throw new FormulaError('too_complex')
  switch (n.k) {
    case 'lit': return n.v
    case 'list': return n.items.map((x) => ev(x, s))
    case 'id': { if (n.n in s.vars) return s.vars[n.n]!; if (n.n in FN && !FN[n.n]!.length) return FN[n.n]!([], s); throw new FormulaError(`unknown_name:${n.n}`, n.p) }
    case 'un': { const v = ev(n.a, s); return n.op === '-' ? -num(v) : !truthy(v) }
    case 'cond': return truthy(ev(n.c, s)) ? ev(n.a, s) : ev(n.b, s)
    case 'call': {
      if (n.fn === 'length' && n.dot === undefined && !n.args.length) throw new FormulaError('need_argument', n.p)
      const lz = LAZY[n.fn]
      if (lz) { if (!n.args.length) throw new FormulaError('need_argument', n.p); return lz(n.args, s) }
      const f = FN[n.fn]
      if (!f) throw new FormulaError(`unknown_function:${n.fn}`, n.p)
      return f(n.args.map((x) => ev(x, s)), s)
    }
    case 'bin': {
      if (n.op === '&&') return truthy(ev(n.a, s)) && truthy(ev(n.b, s))
      if (n.op === '||') return truthy(ev(n.a, s)) || truthy(ev(n.b, s))
      const a = ev(n.a, s), b = ev(n.b, s)
      switch (n.op) {
        case '+': return plus(a, b)
        case '==': return equal(a, b)
        case '!=': return !equal(a, b)
        case '>': return !isEmpty(a) && !isEmpty(b) && compare(a, b) > 0
        case '<': return !isEmpty(a) && !isEmpty(b) && compare(a, b) < 0
        case '>=': return !isEmpty(a) && !isEmpty(b) && compare(a, b) >= 0
        case '<=': return !isEmpty(a) && !isEmpty(b) && compare(a, b) <= 0
        default: return FN[({ '-': 'subtract', '*': 'multiply', '/': 'divide', '%': 'mod', '^': 'pow' } as Record<string, string>)[n.op]!]!([a, b], s)
      }
    }
  }
}
const cache = new Map<string, Node | FormulaError>()
export function compile(src: string): Node {
  let n = cache.get(src)
  if (!n) { try { n = parse(src) } catch (e) { n = e as FormulaError } if (cache.size > 500) cache.clear(); cache.set(src, n) }
  if (n instanceof Error) throw n
  return n
}
export const run = (src: string, env: Env): Val => ev(compile(src), { env, vars: {}, steps: { n: 0 } })
