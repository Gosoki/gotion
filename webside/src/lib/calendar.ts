/** 日历的排版：一周里的横条占哪几格第几行、时间轴上重叠的日程怎么并排，以及日期值和起止时刻互换。 */
import { DAY, addDays, diffDays, hasTime, hm, parseDate, ymd, type DateValue } from './dates'

export const midnight = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate())
/** 日历上的一项。全天的 end 是最后一天（含）；定时的 start、end 是准确时刻 */
export interface CalItem { key: string; title: string; icon?: string | null; note?: string; color: string; start: Date; end: Date; allDay: boolean; movable: boolean; done?: boolean }

export function itemTimes(v: DateValue): Pick<CalItem, 'start' | 'end' | 'allDay'> {
  const allDay = !hasTime(v.start), a = parseDate(v.start), b = v.end ? parseDate(v.end) : a
  return allDay ? { start: midnight(a), end: midnight(b < a ? a : b), allDay } : { start: a, end: b < a ? a : b, allDay }
}
/** 改完时间写回去的值。没有结束时刻的，挪动之后还是没有；提醒跟着走 */
export function timesValue(old: DateValue | undefined, start: Date, end: Date | null, allDay: boolean): DateValue {
  const keep = old?.remind ? { remind: old.remind } : {}
  if (allDay) return { start: ymd(start), ...(end && diffDays(start, end) > 0 ? { end: ymd(end) } : {}), ...keep }
  return { start: start.toISOString(), ...(end && end > start ? { end: end.toISOString() } : {}), ...keep }
}
/** 超过一天的定时日程和全天的一起放在上面，画在时间轴里会占满整列 */
export const onTop = (x: CalItem) => x.allDay || x.end.getTime() - x.start.getTime() >= DAY

export interface Bar<T> { s: T; col: number; len: number; lane: number; head: boolean; tail: boolean }
interface Days { start: Date; end: Date; time?: string }
/** 这一条在这一周里占哪几格（周末可能不显示，不能直接用天数差） */
export const firstIn = (w: Date[], s: Days) => w.findIndex((d) => diffDays(s.start, d) >= 0)
export const lastIn = (w: Date[], s: Days) => w.findLastIndex((d) => diffDays(d, s.end) >= 0)
export const shows = (w: Date[], s: Days) => { const i = firstIn(w, s); return i >= 0 && i <= lastIn(w, s) }
export function weekBars<T extends Days>(w: Date[], spans: T[], max: number): { bars: Bar<T>[]; more: number[]; rows: number } {
  const list = spans.filter((s) => shows(w, s)).sort((x, y) => midnight(x.start).getTime() - midnight(y.start).getTime() || diffDays(y.start, y.end) - diffDays(x.start, x.end) || ((x.time ?? '') < (y.time ?? '') ? -1 : 1))
  const lanes: number[] = [], bars: Bar<T>[] = [], more = Array(w.length).fill(0) as number[]
  for (const s of list) {
    const col = firstIn(w, s), end = lastIn(w, s)
    let lane = lanes.findIndex((x) => x < col)
    if (lane < 0) lane = lanes.push(-1) - 1
    lanes[lane] = end
    if (lane < max) bars.push({ s, col, len: end - col + 1, lane, head: diffDays(w[col]!, s.start) === 0, tail: diffDays(w[end]!, s.end) === 0 }); else for (let i = col; i <= end; i++) more[i]!++
  }
  return { bars, more, rows: Math.min(max, lanes.length) }
}

export interface Slot { item: CalItem; from: number; to: number; left: number; width: number; head: boolean; tail: boolean }
const MIN = 25  // 太短的也要看得清、点得到（分钟）
/** 一天里的定时日程：重叠的一组并排，各占一样宽。from、to 是当天的第几分钟 */
export function daySlots(day: Date, items: CalItem[]): Slot[] {
  const a = midnight(day), b = addDays(a, 1), at = (d: Date) => (d.getHours() * 60 + d.getMinutes())
  const list = items.filter((x) => !onTop(x) && x.start < b && (x.end > a || x.start >= a)).map((item) => {
    const head = item.start >= a, tail = item.end <= b, from = head ? at(item.start) : 0
    return { item, from, to: Math.max(from + MIN, tail ? (item.end.getTime() === b.getTime() ? 1440 : at(item.end)) : 1440), left: 0, width: 1, head, tail }
  }).sort((x, y) => x.from - y.from || y.to - x.to)
  let group: Slot[] = [], ends: number[] = [], edge = -1
  const close = () => { for (const s of group) { s.left /= ends.length; s.width = 1 / ends.length } group = []; ends = [] }
  for (const s of list) {
    if (s.from >= edge) { close(); edge = -1 }
    let c = ends.findIndex((x) => x <= s.from)
    if (c < 0) c = ends.push(0) - 1
    ends[c] = s.to
    s.left = c
    group.push(s)
    edge = Math.max(edge, s.to)
  }
  close()
  return list
}
export const timeText = (x: Pick<CalItem, 'start' | 'end' | 'allDay'>) => (x.allDay ? '' : hm(x.start) + (x.end > x.start ? ` – ${hm(x.end)}` : ''))
