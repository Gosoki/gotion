/** 日历与时间线：行 → 起止日期，以及拖动后的写回。 */
import { diffDays, hasTime, parseDate, ymd, type DateValue } from '@/lib/dates'
import type { Page, Prop } from '@/types'
import type { DbCtx } from './ctx'
import { safeValue } from './engine'
import { isDate } from './formula/run'
import { setMany } from './values'
import { t } from '@/lib/i18n'

export interface Span { row: Page; start: Date; end: Date; time: string; raw?: DateValue }
export const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
export function spanOf(row: Page, p: Prop | undefined, q?: Prop): Span | null {
  if (!p) return null
  const v = safeValue(row, p), x = Array.isArray(v) ? v[0] : v
  if (!x || !isDate(x)) return null
  let end = x.end ?? x.start
  if (q) { const w = safeValue(row, q), y = Array.isArray(w) ? w[0] : w; if (y && isDate(y)) end = y.end ?? y.start }
  if (end < x.start) end = x.start
  return { row, start: midnight(x.start), end: midnight(end), time: x.time ? `${String(x.start.getHours()).padStart(2, '0')}:${String(x.start.getMinutes()).padStart(2, '0')}` : '', raw: p.type === 'date' ? (row.props?.[p.id] as DateValue) : undefined }
}
/** 把某个时间点挪到新的一天，时刻保持不变 */
const onDay = (s: string, d: Date) => { if (!hasTime(s)) return ymd(d); const o = parseDate(s); return new Date(d.getFullYear(), d.getMonth(), d.getDate(), o.getHours(), o.getMinutes()).toISOString() }
export const writeSpan = (db: DbCtx, s: Span | null, row: Page, p: Prop, q: Prop | undefined, start: Date, end: Date) => setMany(spanEdits(s, row, p, q, start, end), [], t('调整日期'))
export function spanEdits(s: Span | null, row: Page, p: Prop, q: Prop | undefined, start: Date, end: Date): { id: string; p: Prop; v: any }[] {
  if (p.type !== 'date' || (q && q.type !== 'date')) return []
  const raw = s?.raw, keep = raw?.remind ? { remind: raw.remind } : {}
  if (q) { const r2 = row.props?.[q.id] as DateValue | undefined; return [{ id: row.id, p, v: { start: raw ? onDay(raw.start, start) : ymd(start), ...keep } }, { id: row.id, p: q, v: { ...r2, start: r2 ? onDay(r2.start, end) : ymd(end), end: undefined } }].map((x) => ({ ...x, v: JSON.parse(JSON.stringify(x.v)) })) }
  const multi = diffDays(start, end) > 0 || (!!raw?.end && hasTime(raw.end))
  return [{ id: row.id, p, v: { start: raw ? onDay(raw.start, start) : ymd(start), ...(multi ? { end: raw?.end ? onDay(raw.end, end) : raw && hasTime(raw.start) ? onDay(raw.start, end) : ymd(end) } : {}), ...keep } }]
}
