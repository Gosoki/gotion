import { getSchema } from '@tiptap/core'
import { EditorState } from '@tiptap/pm/state'
import type { Node } from '@tiptap/pm/model'
import { describe, expect, it } from 'vitest'
import { dropBlocks, nodesIn } from '@/editor/blocks'
import { schemaExtensions } from '@/editor/schema'

const schema = getSchema(schemaExtensions({}))
const P = (s: string) => ({ type: 'paragraph', content: [{ type: 'text', text: s }] })
const make = (content: unknown[]) => EditorState.create({ schema, doc: schema.nodeFromJSON({ type: 'doc', content }) })
const find = (d: Node, s: string) => { let at = -1; d.descendants((n, pos) => { if (n.type.name === 'paragraph' && n.textContent === s) at = pos }); return at }
const all = (d: Node) => { const out: string[] = []; d.descendants((n) => { if (n.isText) out.push(n.text!) }); return out }

describe('拖放成栏', () => {
  it('把折叠列表里的一段拖到它自己旁边：只有一份', () => {
    for (const side of ['left', 'right'] as const) {
      const s = make([P('前'), { type: 'toggle', content: [{ type: 'toggleSummary', content: [{ type: 'text', text: '标题' }] }, { type: 'toggleContent', content: [P('甲'), P('乙')] }] }, P('后')])
      const from = find(s.doc, '甲'), r = { from, to: from + s.doc.nodeAt(from)!.nodeSize }, target = s.doc.child(0).nodeSize
      const tr = dropBlocks(s, r, nodesIn(s.doc, r), { pos: target, side })!
      tr.doc.check()
      expect(all(tr.doc)).toEqual(side === 'left' ? ['前', '甲', '标题', '乙', '后'] : ['前', '标题', '乙', '甲', '后'])
    }
  })
  it('拖到别的块旁边', () => {
    const s = make([P('甲'), P('乙'), P('丙')])
    const r = { from: 0, to: s.doc.child(0).nodeSize }, tr = dropBlocks(s, r, nodesIn(s.doc, r), { pos: find(s.doc, '丙'), side: 'right' })!
    tr.doc.check()
    expect(all(tr.doc)).toEqual(['乙', '丙', '甲'])
  })
})
