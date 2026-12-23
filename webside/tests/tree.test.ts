import { describe, expect, it } from 'vitest'
import { parents, withSubs } from '@/database/tree'
import type { Page } from '@/types'

const row = (id: string, up?: string) => ({ id, props: up ? { up: [up] } : {} }) as unknown as Page
const ids = (l: Page[]) => l.map((r) => r.id).join('')

describe('子项', () => {
  it('互为上级的几行断开一处，不会整圈消失', () => {
    const l = [row('a', 'c'), row('b', 'a'), row('c', 'b'), row('d', 'b'), row('e', 'e'), row('f', '不在这里')], up = parents(l, 'up')
    expect(['a', 'b', 'c'].filter((x) => !up.has(x))).toHaveLength(1)
    expect(up.get('d')).toBe('b')
    expect(up.has('e') || up.has('f')).toBe(false)
  })
  it('只筛选上级：命中的上级带出全部子项，子项自己命中不算', () => {
    const all = [row('a'), row('b', 'a'), row('c', 'b'), row('d'), row('e', 'd')]
    expect(ids(withSubs([all[0]!, all[4]!], all, 'up'))).toBe('abc')
  })
  it('很深的层级不会爆栈', () => {
    const l = Array.from({ length: 20000 }, (_, i) => row(`${i}`, i ? `${i - 1}` : undefined))
    expect(withSubs([l[0]!], l, 'up')).toHaveLength(20000)
    expect(withSubs([l[0]!], [...l].reverse(), 'up')).toHaveLength(20000)
  })
})
