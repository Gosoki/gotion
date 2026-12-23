import { describe, expect, it } from 'vitest'
import { mapProps } from '../src/database/formula/lang'
import { formatPattern, run, text, type Env, type Val } from '../src/database/formula/run'

const data: Record<string, Val> = { Price: 12.5, Qty: 4, Name: '苹果 Apple', Done: true, Empty: null, Tags: ['a', 'b', 'a'], Due: { $: 'date', start: new Date(2026, 0, 31), time: false }, Items: [{ $: 'page', id: 'p1', title: 'P1' }, { $: 'page', id: 'p2', title: 'P2' }] }
const env: Env = { now: () => new Date(2026, 5, 15, 10, 30), weekStart: 1, table: () => null, id: () => 'me', prop: (n, pg) => { if (pg) return ({ p1: 10, p2: 32 } as Record<string, number>)[pg.id]!; if (!(n in data)) throw new Error('unknown_prop:' + n); return data[n]! } }
const f = (s: string) => run(s, env)

describe('公式', () => {
  it('运算符优先级与结合性', () => {
    expect(f('1 + 2 * 3')).toBe(7)
    expect(f('2 ^ 3 ^ 2')).toBe(512)
    expect(f('-2 ^ 2')).toBe(-4)
    expect(f('(1 + 2) * 3 % 4')).toBe(1)
    expect(f('10 - 3 - 2')).toBe(5)
    expect(f('not true or true')).toBe(true)
    expect(f('1 < 2 and 2 < 3 && !false')).toBe(true)
  })
  it('属性、三元、点调用', () => {
    expect(f('prop("Price") * prop("Qty")')).toBe(50)
    expect(f('prop("Done") ? "是" : "否"')).toBe('是')
    expect(f('prop("Name").length()')).toBe(8)
    expect(f('prop("Tags").unique().join("-")')).toBe('a-b')
    expect(f('prop("Items").map(current.prop("Price")).sum()')).toBe(42)
    expect(f('prop("Items").filter(current.prop("Price") > 11).length()')).toBe(1)
    expect(f('empty(prop("Empty"))')).toBe(true)
  })
  it('let / lets / ifs / 列表', () => {
    expect(f('let(x, 5, x * x)')).toBe(25)
    expect(f('lets(a, 2, b, a + 1, a * b)')).toBe(6)
    expect(f('ifs(false, 1, 1 > 2, 2, 3)')).toBe(3)
    expect(f('[3,1,2].sort().map(current * 10 + index)')).toEqual([10, 21, 32])
    expect(f('[1,2,3].at(-1)')).toBe(3)
  })
  it('日期', () => {
    expect(f('prop("Due").dateAdd(1, "months").formatDate("YYYY-MM-DD")')).toBe('2026-02-28')
    expect(f('dateBetween(parseDate("2026-03-10"), parseDate("2026-03-01"), "days")')).toBe(9)
    expect(f('dateBetween(parseDate("2026-03-01"), parseDate("2026-01-31"), "months")')).toBe(1)
    expect(f('formatDate(now(), "HH:mm")')).toBe('10:30')
    expect(formatPattern(new Date(2026, 0, 5), 'YYYY年M月D日 [第]W[周]')).toBe('2026年1月5日 第2周')
  })
  it('文本与数字', () => {
    expect(f('"a" + 1')).toBe('a1')
    expect(f('round(2.345, 2)')).toBe(2.35)
    expect(f('0.1 + 0.2 == 0.3')).toBe(false)
    expect(text(f('0.1 + 0.2'))).toBe('0.3')
    expect(f('"2024-05".replaceAll("[0-9]+", "x")')).toBe('x-x')
    expect(f('1 / 0')).toBe(null)
    expect(f('（1，2）'.replace('，2', ''))).toBe(1)
  })
  it('错误信息', () => {
    expect(() => f('1 +')).toThrow('unexpected_end')
    expect(() => f('foo(1)')).toThrow('unknown_function:foo')
    expect(() => f('prop("没有")')).toThrow('unknown_prop')
    expect(() => f('"abc')).toThrow('unterminated_string')
  })
  it('属性名与 id 互换', () => {
    expect(mapProps('prop("Price") + current.prop("Qty")', (n) => ({ Price: 'p1', Qty: 'q1' })[n])).toBe('prop("p1") + current.prop("q1")')
    expect(mapProps('prop("含\\"引号")', (n) => (n === '含"引号' ? 'x' : undefined))).toBe('prop("x")')
  })
})
