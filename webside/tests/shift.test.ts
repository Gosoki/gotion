import { describe, expect, it } from 'vitest'
import { follow, type Bar } from '@/database/shift'
import { ymd } from '@/lib/dates'

// 2026-06-01 是周一
const day = (n: number) => new Date(2026, 5, n), bar = (a: number, b = a): Bar => ({ start: day(a), end: day(b) })
const show = (m: Map<string, Bar>) => Object.fromEntries([...m].map(([k, b]) => [k, `${Number(ymd(b.start).slice(8))}-${Number(ymd(b.end).slice(8))}`]))
const net = (o: Record<string, string[]>) => new Map(Object.entries(o))

describe('依赖顺延', () => {
  const spans = new Map([['a', bar(1, 3)], ['b', bar(5, 6)], ['c', bar(7, 8)], ['d', bar(20, 21)]]), next = net({ a: ['b'], b: ['c'], c: ['d'] })
  it('撞上才往后挪，一环推一环，够远的不动', () => {
    expect(show(follow('a', bar(1, 4), spans, next, 'overlap'))).toEqual({ a: '1-4' })
    expect(show(follow('a', bar(3, 5), spans, next, 'overlap'))).toEqual({ a: '3-5', b: '6-7', c: '8-9' })
    expect(show(follow('a', bar(1, 2), spans, next, 'overlap'))).toEqual({ a: '1-2' })
  })
  it('保持间隔：往前往后都整串跟着，但不越过没动的前置', () => {
    expect(show(follow('a', bar(3, 5), spans, next, 'gap'))).toEqual({ a: '3-5', b: '7-8', c: '9-10', d: '22-23' })
    const two = new Map([['a', bar(5, 9)], ['x', bar(5, 8)], ['b', bar(10, 11)]])
    expect(show(follow('a', bar(1, 5), two, net({ a: ['b'], x: ['b'] }), 'gap'))).toEqual({ a: '1-5', b: '9-10' })
  })
  it('只改开始日、关掉顺延、没有日期的条目都不牵连别人', () => {
    expect(show(follow('a', bar(2, 3), spans, next, 'gap'))).toEqual({ a: '2-3' })
    expect(show(follow('a', bar(9, 11), spans, next, 'off'))).toEqual({ a: '9-11' })
    expect(show(follow('a', bar(9, 11), spans, net({ a: ['没有日期'], 没有日期: ['c'] }), 'gap'))).toEqual({ a: '9-11' })
  })
  it('有两个前置时听更晚的那个，不会挪两次', () => {
    const m = new Map([['a', bar(1, 2)], ['b', bar(3, 4)], ['c', bar(3, 8)], ['d', bar(9, 10)]])
    expect(show(follow('a', bar(3, 4), m, net({ a: ['b', 'c'], b: ['d'], c: ['d'] }), 'overlap'))).toEqual({ a: '3-4', b: '5-6', c: '5-10', d: '11-12' })
  })
  it('避开周末：开始日落到下周一，工作日天数不变', () => {
    const m = new Map([['a', bar(1, 3)], ['b', bar(4, 5)]])
    expect(show(follow('a', bar(3, 5), m, net({ a: ['b'] }), 'overlap', true))).toEqual({ a: '3-5', b: '8-9' })
    expect(show(follow('a', bar(2, 4), m, net({ a: ['b'] }), 'overlap', true))).toEqual({ a: '2-4', b: '5-8' })
  })
  it('互相依赖不会死循环，很长的链也不会爆栈', () => {
    expect(show(follow('a', bar(3, 5), spans, net({ a: ['b'], b: ['c', 'a'], c: ['a', 'b'] }), 'overlap'))).toEqual({ a: '3-5', b: '6-7', c: '8-9' })
    const n = 20000, m = new Map(Array.from({ length: n }, (_, i) => [`${i}`, { start: new Date(2026, 0, 1 + i), end: new Date(2026, 0, 1 + i) }]))
    const out = follow('0', { start: day(1), end: day(1) }, m, new Map(Array.from({ length: n - 1 }, (_, i) => [`${i}`, [`${i + 1}`]])), 'gap')
    expect(out.size).toBe(n)
  })
})
