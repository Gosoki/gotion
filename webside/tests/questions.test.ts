import { expect, test } from 'vitest'
import { visible } from '@/database/questions'

const qs = [{ id: 'go' }, { id: 'food', when: { id: 'go', any: ['y'] } }, { id: 'why', when: { id: 'food' } }, { id: 'lost', when: { id: 'removed' } }]
const ids = (v: Record<string, unknown>) => visible(qs, v).map((q) => q.id).join()

test('按回答显示后续题目', () => {
  expect(ids({})).toBe('go,lost')
  expect(ids({ go: 'y' })).toBe('go,food,lost')
  expect(ids({ go: ['n', 'y'], food: '花生' })).toBe('go,food,why,lost')
})
test('依赖的题目被隐藏时，已经填过的内容不再算数', () => expect(ids({ go: 'n', food: '花生' })).toBe('go,lost'))
