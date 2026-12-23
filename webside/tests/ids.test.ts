import { expect, it } from 'vitest'
import { posBetween, posSequence } from '@/lib/ids'

it('排序键：一条条往后、往前加，键不会越来越长', () => {
  for (const start of ['V', 'zzzy', '0001', 'az0k9ZZZZ']) {
    let a = start, b = start
    for (let i = 0; i < 3000; i++) {
      const n = posBetween(a, null), m = posBetween(null, b)
      expect(n > a && m < b && posBetween(m, b) < b && posBetween(a, n) > a).toBe(true)
      a = n; b = m
    }
    expect(Math.max(a.length, b.length)).toBeLessThanOrEqual(start.length + 6)
  }
  const s = posSequence(500, 'V')
  expect([...new Set(s)].sort()).toEqual(s)
})
it('排序键：和后端 pos_between 的结果一致', () => {
  const l: [string | null, string | null][] = [['V', null], [null, 'V'], ['V0000z', null], ['zzV', null], [null, '001'], ['A', 'C'], ['A', 'B']]
  expect(l.map(([a, b]) => posBetween(a, b))).toEqual(['V00001', 'Uzzzzz', 'V00011', 'zzV00001', '000zzzzz', 'B', 'AV'])
})
