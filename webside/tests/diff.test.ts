import { getSchema } from '@tiptap/core'
import { expect, test } from 'vitest'
import { diffDocs, lcs } from '@/editor/diff'
import { schemaExtensions } from '@/editor/schema'

const schema = getSchema(schemaExtensions({ editable: false } as any))
const p = (text: string, id = text) => ({ type: 'paragraph', attrs: { id }, content: text ? [{ type: 'text', text }] : [] })
const doc = (...content: any[]) => schema.nodeFromJSON({ type: 'doc', content })
const run = (a: any, b: any) => { const d = diffDocs(a, b); return { added: d.added, removed: d.removed, n: d.decorations.length, at: d.decorations.map((x) => b.textBetween(x.from, x.to, '|')) } }

test('最长公共子序列', () => {
  expect(lcs([...'abcde'], [...'xbcye'])).toEqual([[1, 1], [2, 2], [4, 4]])
  expect(lcs([], ['a'])).toEqual([])
})
test('相同的文档没有差别', () => { expect(run(doc(p('一'), p('二')), doc(p('一'), p('二'))).n).toBe(0) })
test('新增整段、删除整段', () => {
  expect(run(doc(p('甲甲甲'), p('丙丙丙')), doc(p('甲甲甲'), p('乙乙'), p('丙丙丙')))).toEqual({ added: 2, removed: 0, n: 1, at: ['乙乙'] })
  expect(run(doc(p('甲甲甲'), p('乙乙'), p('丙丙丙')), doc(p('甲甲甲'), p('丙丙丙')))).toMatchObject({ added: 0, removed: 2, n: 1 })
})
test('同一段里只标改动的词', () => {
  const r = run(doc(p('the quick brown fox jumps', 'x')), doc(p('the quick red fox jumps', 'x')))
  expect(r).toMatchObject({ added: 3, removed: 5, n: 2 })
  expect(r.at).toContain('red')
})
test('嵌套列表与折叠内部逐处对比', () => {
  const li = (s: string) => ({ type: 'listItem', content: [p(s)] }), ul = (...x: any[]) => ({ type: 'bulletList', content: x })
  expect(run(doc(ul(li('one two three'), li('four five'))), doc(ul(li('one two three'), li('new item'), li('four five'))))).toMatchObject({ added: 8, removed: 0, n: 1 })
})
