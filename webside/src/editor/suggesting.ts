/**
 * 建议编辑：开启后，自己的每次改动都改写成「建议」而不直接生效。
 * 文字用 sugIns / sugDel 两种标记，整块的增删记在块属性 sug 上；后端 render.py 的 original() 按同样的约定还原原文。
 */
import { Extension, Mark, type Editor } from '@tiptap/core'
import { Fragment, Slice, type Node as PMNode } from '@tiptap/pm/model'
import { Plugin, PluginKey, Selection, TextSelection, type EditorState, type Transaction } from '@tiptap/pm/state'
import { AttrStep, canJoin, ReplaceStep, Transform } from '@tiptap/pm/transform'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import { ySyncPluginKey } from '@tiptap/y-tiptap'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { session } from '@/store/session'
import { toast } from '@/store/ui'

export interface Tag { id: string; by: string; at: number }
type BlockTag = Tag & { t: 'ins' | 'del' }
const KEY = new PluginKey<DecorationSet>('suggesting')
/** 接受 / 拒绝建议时直接改文档 */
const DIRECT = 'sug-direct'

const tagMark = (name: 'sugIns' | 'sugDel', tag: 'ins' | 'del') => Mark.create({
  // 新增标记向后延续：输入法在它后面组字时能直接接着写。非建议模式下由 ready() 拦住，不会把别人的标记带走
  name, inclusive: tag === 'ins', excludes: name, priority: 90,
  addAttributes: () => Object.fromEntries((['id', 'by', 'at'] as const).map((k) => [k, { default: null, parseHTML: (e: HTMLElement) => e.getAttribute(`data-sug-${k}`), renderHTML: (a: any) => ({ [`data-sug-${k}`]: a[k] }) }])),
  parseHTML: () => [{ tag: `${tag}[data-sug-id]`, priority: 90 }],
  renderHTML: ({ HTMLAttributes }) => [tag, { class: `sug-${tag}`, ...HTMLAttributes }, 0],
})
export const SugIns = tagMark('sugIns', 'ins'), SugDel = tagMark('sugDel', 'del')

const me = () => session.user?.id ?? ''
const blockOf = (n: PMNode) => n.attrs.sug as BlockTag | null | undefined
/** 文字记在标记上；提及、行内公式这类行内元件记在属性上（Yjs 只给文字存标记） */
const tagOf = (n: PMNode, t: 'ins' | 'del') => (n.isText ? n.marks.find((m) => m.type.name === (t === 'ins' ? 'sugIns' : 'sugDel'))?.attrs as Tag | undefined : blockOf(n)?.t === t ? blockOf(n)! : undefined)
const insOf = (n: PMNode) => tagOf(n, 'ins'), delOf = (n: PMNode) => tagOf(n, 'del')
const mine = (x?: Tag | null) => !!x && x.by === me()

/** 这个位置在不在自己新增的块里 */
const myBlock = (doc: PMNode, pos: number) => { const $p = doc.resolve(pos); for (let d = $p.depth; d > 0; d--) { const s = blockOf($p.node(d)); if (s?.t === 'ins') return mine(s) } return false }
/** 这段内容是不是全都是自己刚提议新增的（那就可以直接改，不用再叠一层建议） */
function own(doc: PMNode, from: number, to: number): boolean {
  let ok = true
  if (to > from) doc.nodesBetween(from, to, (n, pos, parent) => {
    if (!ok) return false
    // 自己新增的块里也可能有别人写的字，所以要一直查到文字；代码块里的字不带标记，跟着块走
    if (n.isInline) { ok = mine(insOf(n)) || (!!parent && !parent.type.allowsMarkType(doc.type.schema.marks.sugIns!) && myBlock(doc, pos)); return false }
    if (pos < from) return true
    const s = blockOf(n)
    ok = s ? s.t === 'ins' && mine(s) : myBlock(doc, pos)
    return ok
  })
  return ok
}
/** 紧挨着自己的上一处建议时沿用同一个编号，连续修改算一条 */
function tagAt(doc: PMNode, from: number, to = from): Tag {
  const a = doc.resolve(from), b = doc.resolve(to)
  const near = [a.nodeBefore, b.nodeAfter, a.nodeAfter].flatMap((n) => (n ? [insOf(n), delOf(n)] : [])).find(mine)
  if (near) return { id: near.id, by: near.by, at: near.at }
  for (let d = a.depth; d > 0; d--) { const s = blockOf(a.node(d)); if (s?.t === 'ins' && mine(s)) return { id: s.id, by: s.by, at: s.at } }
  return { id: shortId(), by: me(), at: Date.now() }
}
/** 外层已经整块标成新增，里面的块就不必再标 */
const inside = (doc: PMNode, pos: number) => { const $p = doc.resolve(pos); for (let d = $p.depth; d > 0; d--) if (blockOf($p.node(d))?.t === 'ins') return true; return false }
/** 一次事务的净变化：旧文档的 [from, to] 换成了 slice */
function change(tr: Transaction): { from: number; to: number; slice: Slice } | null {
  const s = tr.steps[0]
  if (tr.steps.length === 1 && s instanceof ReplaceStep) return { from: s.from, to: s.to, slice: s.slice }
  const from = tr.before.content.findDiffStart(tr.doc.content), end = tr.before.content.findDiffEnd(tr.doc.content)
  if (from === null || !end) return null
  const over = Math.max(0, from - Math.min(end.a, end.b))
  return { from, to: end.a + over, slice: tr.doc.slice(from, end.b + over) }
}

function convert(tr: Transaction, state: EditorState): Transaction | null {
  const c = change(tr)
  if (!c) return tr
  const { from, to, slice } = c, { sugIns, sugDel } = state.schema.marks, end0 = from + slice.size
  if (own(state.doc, from, to) && own(tr.doc, from, Math.min(tr.doc.content.size, end0))) return tr
  const tag = tagAt(state.doc, from, to), out = state.tr, bin: [number, number][] = []
  let blocked = false
  if (slice.size) {
    out.replace(to, to, slice)
    const end = out.mapping.map(to, 1)
    out.doc.nodesBetween(to, end, (n, pos) => {
      if (n.isInline) {
        if (!n.isText) { if ('sug' in n.attrs) out.setNodeAttribute(pos, 'sug', { ...tag, t: 'ins' }); return false }
        const a = Math.max(pos, to), b = Math.min(pos + n.nodeSize, end)
        out.removeMark(a, b, sugDel).addMark(a, b, sugIns!.create(tag))
        return false
      }
      if (pos >= to) {
        // 「转换成标题」这类操作会带着旧块的编号，新旧两块不能同号
        if (to > from && n.attrs.id) out.setNodeAttribute(pos, 'id', shortId())
        if ('sug' in n.attrs) out.setNodeAttribute(pos, 'sug', inside(out.doc, pos) ? null : { ...tag, t: 'ins' })
      }
      if (n.isTextblock && !n.type.allowsMarkType(sugIns!) && pos < to) blocked = true
      return true
    })
  }
  if (to > from) state.doc.nodesBetween(from, to, (n, pos, parent) => {
    const a = Math.max(pos, from), b = Math.min(pos + n.nodeSize, to)
    if (n.isInline) {
      if (parent && !parent.type.allowsMarkType(sugDel!)) blocked = true
      else if (mine(insOf(n))) bin.push([a, b])
      else if (!delOf(n)) { if (n.isText) out.addMark(a, b, sugDel!.create(tag)); else if ('sug' in n.attrs) out.setNodeAttribute(pos, 'sug', { ...tag, t: 'del' }) }
      return false
    }
    if (pos < from || pos + n.nodeSize > to || !('sug' in n.attrs)) return true
    const s = blockOf(n)
    if (s ? s.t === 'ins' && mine(s) : myBlock(state.doc, pos)) { if (!own(state.doc, a, b)) return true; bin.push([a, b]) }
    else if (!s) out.setNodeAttribute(pos, 'sug', { ...tag, t: 'del' })
    return false
  })
  if (blocked) { toast(t('代码块不支持逐字建议，请先切回直接编辑')); return null }
  for (const [a, b] of bin.reverse()) out.delete(a, b)
  const back = !slice.size && state.selection.empty && state.selection.from > from
  if (!out.docChanged) {
    let inline = false
    state.doc.nodesBetween(from, to, (n) => { inline ||= n.isInline })
    if (!inline) { toast(t('建议模式下不能合并段落')); return null }
  }
  // 光标：新增时停在新内容里的原位置；向前删时停在被删文字之前，并越过已经划掉的部分
  const s = tr.selection.from
  let at = slice.size ? out.mapping.slice(1).map(to + Math.min(Math.max(0, s - from), slice.size)) : out.mapping.map(back ? from : to, -1)
  if (back) for (let n = out.doc.resolve(at).nodeBefore; n && delOf(n); n = out.doc.resolve(at).nodeBefore) at -= n.nodeSize
  out.setSelection(TextSelection.near(out.doc.resolve(Math.min(at, out.doc.content.size)), -1))
  for (const [k, v] of Object.entries((tr as any).meta as Record<string, unknown>)) out.setMeta(k, v)
  return out.setMeta('sug', true).scrollIntoView()
}

/** 块属性与着色：只读的编辑器（历史版本等）也要有，否则内容会被当成不合结构 */
export const SugBlocks = Extension.create({
  name: 'sugBlocks',
  addGlobalAttributes() {
    const types = ['paragraph', 'heading', 'listItem', 'taskItem', 'bulletList', 'orderedList', 'taskList', 'codeBlock', 'blockquote', 'horizontalRule', 'callout', 'toggle', 'columns', 'tabs', 'table', 'mathBlock', 'image', 'video', 'audio', 'file', 'embed', 'bookmark', 'pageLink', 'database', 'syncedBlock', 'toc', 'breadcrumb', 'button', 'mention', 'mathInline', 'hardBreak']
    return [{ types, attributes: { sug: { default: null, keepOnSplit: false, rendered: false } } }]
  },
  addProseMirrorPlugins: () => [new Plugin<DecorationSet>({
    key: KEY,
    state: { init: (_, s) => paint(s.doc), apply: (tr, old) => (tr.docChanged ? paint(tr.doc) : old) },
    props: { decorations(s) { return KEY.getState(s) } },
  })],
})

/** 只是在一段文字里增删，不涉及块结构 */
function plain(tr: Transaction): boolean {
  const s = tr.steps[0]
  if (tr.steps.length !== 1 || !(s instanceof ReplaceStep) || !s.slice.content.content.every((n) => n.isInline)) return false
  const a = tr.before.resolve(s.from)
  return a.parent.isTextblock && a.sameParent(tr.before.resolve(s.to))
}
/** 建议必须能原样退回：全部拒绝要等于没改过，否则（如表格加行、列表缩进）会留下拒绝不掉的改动；全部接受也不能比直接改多出空段落或少了文字 */
function reversible(old: PMNode, now: PMNode, tr: Transaction): boolean {
  const after = (d: PMNode, accept: boolean) => { const x = new Transform(d); resolve(x, collect(d), accept); return x.doc }
  const same = (d: PMNode) => JSON.stringify(after(d, false).toJSON(), (k, v) => (k === 'id' || k === 'sug' ? undefined : v))
  const blanks = (d: PMNode) => { let n = 0; d.descendants((x) => { if (x.isTextblock && !x.childCount) n++ }); return n }
  try {
    if (same(old) !== same(now)) return false
    const a = after(now, true), b = after(tr.doc, true)
    return a.textContent === b.textContent && blanks(a) <= blanks(b)
  } catch { return false }
}

export const Suggesting = Extension.create<{ on: () => boolean }>({
  name: 'suggesting',
  priority: 50,
  addOptions: () => ({ on: () => false }),
  dispatchTransaction({ transaction: tr, next }) {
    if (!this.options.on() || !tr.docChanged || tr.getMeta(ySyncPluginKey) || tr.getMeta(DIRECT) || tr.steps.every((s) => s instanceof AttrStep)) { next(tr); return }
    const out = convert(tr, this.editor.state)
    if (!out) return
    if (out !== tr && !plain(tr) && !reversible(this.editor.state.doc, out.doc, tr)) { toast(t('建议模式下不支持这个操作，请先切回直接编辑')); return }
    next(out)
  },
  addProseMirrorPlugins() {
    const { on } = this.options
    return [new Plugin({
      props: {
        // 复制出来的内容不带着原来的建议标记
        transformPasted: (s) => new Slice(bare(s.content), s.openStart, s.openEnd),
        handleDOMEvents: {
          // 组字开始前：先把选中的文字改成「删除」，再在光标处备好标记
          compositionstart(v) {
            if (on() && !v.state.selection.empty) v.dispatch(v.state.tr.deleteSelection())
            const x = ready(v.state, on())
            if (x) v.dispatch(x)
            return false
          },
        },
      },
      // 光标处预先备好「新增」标记，文字一落下就带着，不必事后改写。组字途中不能动：ProseMirror 遇到新的预备标记会中断组字
      appendTransaction: (trs, _old, s) => (trs.some((x) => x.getMeta('composition') !== undefined) ? null : ready(s, on())),
    })]
  },
})
function ready(s: EditorState, on: boolean): Transaction | null {
  const { selection: x } = s, ins = s.schema.marks.sugIns!
  if (!x.empty || !(x instanceof TextSelection) || !x.$from.parent.type.allowsMarkType(ins)) return null
  const now = s.storedMarks ?? x.$from.marks(), has = now.find((m) => m.type === ins)
  if (!on) return has && !s.storedMarks && !(x.$from.nodeAfter && has.isInSet(x.$from.nodeAfter.marks)) ? s.tr.setStoredMarks(has.removeFromSet(now)) : null
  if (has && mine(has.attrs as Tag)) return null
  return s.tr.setStoredMarks(ins.create(tagAt(s.doc, x.from)).addToSet(now.filter((m) => m.type.name !== 'sugDel')))
}
const bare = (f: Fragment): Fragment => {
  const out: PMNode[] = []
  f.forEach((n) => { if (n.isText) out.push(n.mark(n.marks.filter((m) => !m.type.name.startsWith('sug')))); else out.push(n.copy(bare(n.content))) })
  return Fragment.fromArray(out)
}
function paint(doc: PMNode): DecorationSet {
  const out: Decoration[] = []
  doc.descendants((n, pos) => { if (n.isText) return false; const s = blockOf(n); if (s) out.push(Decoration.node(pos, pos + n.nodeSize, { class: `sug-b-${s.t}`, 'data-sug-id': s.id })); return true })
  return DecorationSet.create(doc, out)
}

// ── 汇总与处理 ───────────────────────────────────────────
interface Part { from: number; to: number; t: 'ins' | 'del'; node: boolean; tag: Tag }
export interface Suggestion extends Tag { from: number; ins: string; del: string; parts: Part[] }
export function collect(doc: PMNode): Suggestion[] {
  const by = new Map<string, Suggestion>()
  const add = (s: Tag, x: Part, text: string) => {
    const g = by.get(s.id) ?? { id: s.id, by: s.by, at: Number(s.at), from: x.from, ins: '', del: '', parts: [] }
    g.parts.push(x)
    g[x.t] += text
    by.set(s.id, g)
  }
  doc.descendants((n, pos) => {
    if (n.isText) {
      const i = insOf(n), d = delOf(n), text = n.text!
      if (d) add(d, { from: pos, to: pos + n.nodeSize, t: 'del', node: false, tag: d }, text)
      if (i) add(i, { from: pos, to: pos + n.nodeSize, t: 'ins', node: false, tag: i }, d ? '' : text)
      return false
    }
    const s = blockOf(n)
    if (s) add(s, { from: pos, to: pos + n.nodeSize, t: s.t, node: true, tag: s }, s.t === 'del' ? `${n.textContent || '▫︎'} ` : n.isAtom ? '▫︎' : '¶')
    return true
  })
  return [...by.values()]
}
export function settle(e: Editor, accept: boolean, id?: string) {
  const tr = e.state.tr.setMeta(DIRECT, true)
  resolve(tr, collect(e.state.doc).filter((s) => !id || s.id === id), accept)
  if (tr.docChanged) e.view.dispatch(tr.setSelection(Selection.near(tr.doc.resolve(Math.min(tr.selection.from, tr.doc.content.size)))))
}
function resolve(tr: Transform, list: Suggestion[], accept: boolean) {
  const { sugIns, sugDel } = tr.doc.type.schema.marks
  const parts = list.flatMap((s) => s.parts).sort((a, b) => b.from - a.from || Number(a.node) - Number(b.node))
  const gone: [number, number][] = []
  // 从后往前处理，前面的位置不受影响；块内的文字先于块本身
  for (const p of parts) {
    const keep = (p.t === 'ins') === accept
    if (!p.node) {
      const n = tr.doc.nodeAt(p.from)
      if (!n) continue
      // 同一段文字可能既是别人的新增、又被提议删除，已经删掉的就不再处理
      if (gone.some(([a, b]) => p.from >= a && p.to <= b)) continue
      if (keep) tr.removeMark(p.from, p.to, (p.t === 'ins' ? sugIns : sugDel)!.create({ id: p.tag.id, by: p.tag.by, at: p.tag.at }))
      else { tr.delete(p.from, p.to); gone.push([p.from, p.to]) }
      continue
    }
    const n = tr.doc.nodeAt(p.from)
    if (!n || !blockOf(n)) continue
    if (keep) { tr.setNodeAttribute(p.from, 'sug', null); continue }
    // 拒绝「回车拆出来的新段」：里面还留着原文，就并回上一段
    let rest = false
    if (p.t === 'ins') n.descendants((x, _p, up) => { rest ||= x.isText && !!up?.type.allowsMarkType(sugIns!); return !rest })
    if (n.isTextblock && !n.type.allowsMarkType(sugIns!)) rest = false
    const depth = n.isTextblock ? 1 : 2
    if (rest && canJoin(tr.doc, p.from)) { try { tr.join(p.from, depth) } catch { tr.join(p.from) } } else if (rest) tr.setNodeAttribute(p.from, 'sug', null)
    else tr.deleteRange(p.from, p.from + n.nodeSize)
  }
}
