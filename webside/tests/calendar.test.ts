import { describe, expect, it } from 'vitest'
import { daySlots, itemTimes, onTop, timesValue, weekBars, type CalItem } from '@/lib/calendar'
import { formatDate, ymd } from '@/lib/dates'

const D = (d: number, h = 0, m = 0) => new Date(2026, 4, d, h, m)
const ev = (key: string, start: Date, end = start, allDay = false): CalItem => ({ key, title: key, color: 'blue', start, end, allDay, movable: true })
const at = (l: ReturnType<typeof daySlots>) => Object.fromEntries(l.map((s) => [s.item.key, [s.from, s.to, s.left, s.width]]))

describe('日历排版', () => {
  it('重叠的并排，隔开的各占整列；太短的撑到看得见', () => {
    const r = at(daySlots(D(10), [ev('a', D(10, 9), D(10, 11)), ev('b', D(10, 10), D(10, 12)), ev('c', D(10, 11), D(10, 11, 30)), ev('d', D(10, 15)), ev('别的天', D(11, 9))]))
    expect(r).toEqual({ a: [540, 660, 0, 0.5], b: [600, 720, 0.5, 0.5], c: [660, 690, 0, 0.5], d: [900, 925, 0, 1] })
  })
  it('跨午夜的两天各画一段，超过一天的放到上面', () => {
    const night = ev('夜班', D(10, 22), D(11, 6)), trip = ev('出差', D(10, 9), D(12, 18))
    expect(at(daySlots(D(10), [night, trip]))).toEqual({ 夜班: [1320, 1440, 0, 1] })
    expect(at(daySlots(D(11), [night, trip]))).toEqual({ 夜班: [0, 360, 0, 1] })
    expect(daySlots(D(12), [night])).toEqual([])
    expect([onTop(night), onTop(trip)]).toEqual([false, true])
    expect(at(daySlots(D(10), [ev('到零点', D(10, 23), D(11))]))).toEqual({ 到零点: [1380, 1440, 0, 1] })
    expect(daySlots(D(11), [ev('到零点', D(10, 23), D(11))])).toEqual([])
  })
  it('一周里的横条：能并到同一行就并，放不下的计数', () => {
    const w = [4, 5, 6, 7, 8, 9, 10].map((d) => D(d)), r = weekBars(w, [ev('长', D(1), D(5), true), ev('短', D(6), D(6), true), ev('并', D(5), D(7), true)], 1)
    expect(r.bars.map((b) => [b.s.key, b.col, b.len, b.lane, b.head, b.tail])).toEqual([['长', 0, 2, 0, false, true], ['短', 2, 1, 0, true, true]])
    expect(r.more).toEqual([0, 1, 1, 1, 0, 0, 0])
  })
  it('同一天的起止只写一次日期', () => {
    expect(formatDate(timesValue(undefined, D(3, 9), D(3, 10, 30), false), 'ymd')).toBe('2026-05-03 09:00 → 10:30')
    expect(formatDate(timesValue(undefined, D(3, 22), D(4, 6), false), 'ymd')).toBe('2026-05-03 22:00 → 2026-05-04 06:00')
    expect(formatDate({ start: '2026-05-03', end: '2026-05-05' }, 'ymd')).toBe('2026-05-03 → 2026-05-05')
  })
  it('写回去的值：全天只留日期，提醒跟着走，读回来还是同一段', () => {
    expect(timesValue({ start: '2026-05-01', remind: '1d' }, D(3), D(5), true)).toEqual({ start: '2026-05-03', end: '2026-05-05', remind: '1d' })
    expect(timesValue(undefined, D(3), D(3), true)).toEqual({ start: '2026-05-03' })
    const v = timesValue(undefined, D(3, 9), D(3, 10, 30), false)
    expect(itemTimes(v)).toEqual({ start: D(3, 9), end: D(3, 10, 30), allDay: false })
    expect(timesValue(undefined, D(3, 9), null, false).end).toBeUndefined()
    expect(ymd(itemTimes({ start: '2026-05-09', end: '2026-05-02' }).end)).toBe('2026-05-09')
  })
})
