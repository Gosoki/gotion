/**
 * 块级操作：选中整块、移动、转换、复制、删除、拖成分栏。
 * 全部是纯函数（state → transaction），键盘、菜单、拖拽共用一套。
 */
import { Fragment, type Node as PMNode, type ResolvedPos, Slice, type Schema } from '@tiptap/pm/model'
import { type EditorState, Selection, TextSelection, type Transaction, NodeSelection } from '@tiptap/pm/state'
import type { Mappable } from '@tiptap/pm/transform'
import { shortId } from '@/lib/ids'

const CONTAINERS = new Set(['doc', 'toggleContent', 'column', 'tab', 'callout', 'blockquote'])
const LISTS = new Set(['bulletList', 'orderedList', 'taskList'])
const ITEMS = new Set(['listItem', 'taskItem'])
export const isList = (n?: PMNode | null) => !!n && LISTS.has(n.type.name)
export const isItem = (n?: PMNode | null) => !!n && ITEMS.has(n.type.name)

/** 用户眼中的「一个块」：普通块、列表里的每一项、列表项里的后续块。 */
export function isBlock(n: PMNode, parent: PMNode, index: number): boolean {
  if (LISTS.has(parent.type.name)) return true
  if (LISTS.has(n.type.name)) return false
  return CONTAINERS.has(parent.type.name) || (ITEMS.has(parent.type.name) && index > 0)
}
export interface BlockRef { pos: number; node: PMNode; end: number }
export function blockAt($p: ResolvedPos): BlockRef | null {
  const after = $p.nodeAfter
  if (after && !after.isInline && isBlock(after, $p.parent, $p.index())) return { pos: $p.pos, node: after, end: $p.pos + after.nodeSize }
  for (let d = $p.depth; d > 0; d--) if (isBlock($p.node(d), $p.node(d - 1), $p.index(d - 1))) return { pos: $p.before(d), node: $p.node(d), end: $p.after(d) }
  return null
}

// ── 整块选区 ─────────────────────────────────────────────
/** 选中同一层级里连续的若干块。继承 Selection，复制 / 剪切 / 删除沿用 ProseMirror 的默认行为。 */
export class BlockSelection extends Selection {
  constructor($a: ResolvedPos, $h: ResolvedPos, public fromHead = false) { super($a, $h) }
  override map(doc: PMNode, mapping: Mappable): Selection {
    const a = mapping.mapResult(this.from, 1), b = mapping.mapResult(this.to, -1)
    if (b.pos <= a.pos) return Selection.near(doc.resolve(a.pos))
    const $a = doc.resolve(a.pos), $b = doc.resolve(b.pos)
    return $a.sameParent($b) && $a.parent.isBlock && !$a.parent.isTextblock ? new BlockSelection($a, $b, this.fromHead) : Selection.near($a)
  }
  override eq(o: Selection) { return o instanceof BlockSelection && o.from === this.from && o.to === this.to }
  override content() { return new Slice(this.$from.parent.content.cut(this.$from.parentOffset, this.$to.parentOffset), 0, 0) }
  override toJSON() { return { type: 'blocks', from: this.from, to: this.to } }
  static override fromJSON(doc: PMNode, j: { from: number; to: number }) { return new BlockSelection(doc.resolve(j.from), doc.resolve(j.to)) }
  /** 覆盖两个位置所在块的最小同级范围 */
  static between(doc: PMNode, a: number, b: number): BlockSelection | null {
    const $a = doc.resolve(Math.min(a, b)), $b = doc.resolve(Math.max(a, b))
    const x = blockAt($a), y = blockAt($b)
    if (!x || !y) return null
    let $x = doc.resolve(x.pos), $y = doc.resolve(y.pos)
    while (!($x.sameParent($y))) {
      if ($x.depth >= $y.depth && $x.depth > 0) $x = doc.resolve($x.before())
      else if ($y.depth > 0) $y = doc.resolve($y.before())
      else return null
    }
    const n = $y.nodeAfter
    return n ? new BlockSelection($x, doc.resolve($y.pos + n.nodeSize), a > b) : null
  }
}
BlockSelection.prototype.visible = false
try { Selection.jsonID('blocks', BlockSelection) } catch { /* 热更新时重复注册 */ }

export interface Range { from: number; to: number }
/** 当前要操作的块范围：整块选区优先，否则是光标 / 选区涉及的块。 */
export function currentRange(state: EditorState): Range | null {
  const s = state.selection
  if (s instanceof BlockSelection) return { from: s.from, to: s.to }
  if (s instanceof NodeSelection && !s.node.isInline) return { from: s.from, to: s.to }
  if (!s.from && s.to === state.doc.content.size) return { from: 0, to: s.to }  // 全选
  const r = BlockSelection.between(state.doc, s.from, s.to)
  return r && { from: r.from, to: r.to }
}
export function nodesIn(doc: PMNode, r: Range): PMNode[] {
  const $f = doc.resolve(r.from), out: PMNode[] = []
  $f.parent.content.cut($f.parentOffset, $f.parentOffset + (r.to - r.from)).forEach((n) => out.push(n))
  return out
}

// ── 增删的底层 ───────────────────────────────────────────
const para = (s: Schema) => s.nodes.paragraph!.create({ id: shortId() })
/** 删除一段块，并收拾留下的空壳：空列表、空分栏、空标注。返回被删位置（映射后）。 */
export function removeRange(tr: Transaction, from: number, to: number): void {
  const $f = tr.doc.resolve(from), p = $f.parent, s = p.type.schema
  if (from !== $f.start() || to !== $f.end()) { tr.delete(from, to); return }
  const d = $f.depth, t = p.type.name
  if (LISTS.has(t)) removeRange(tr, $f.before(d), $f.after(d))
  else if (t === 'column') {
    const cols = $f.node(d - 1), at = $f.before(d - 1)
    tr.delete($f.before(d), $f.after(d))
    if (cols.childCount === 2) { const left = tr.doc.nodeAt(at)!; tr.replaceWith(at, at + left.nodeSize, left.firstChild!.content) }
    else if (cols.childCount === 1) tr.replaceWith(at, at + (tr.doc.nodeAt(at)?.nodeSize ?? 0), para(s))
  } else if (t === 'toggleContent' || ITEMS.has(t)) tr.delete(from, to)
  else tr.replaceWith(from, to, para(s))
}
const listFor = (s: Schema, item: PMNode, like?: PMNode | null) => (item.type.name === 'taskItem' ? s.nodes.taskList! : like?.type.name === 'orderedList' ? s.nodes.orderedList! : s.nodes.bulletList!)
function toItem(list: PMNode, n: PMNode): PMNode | null {
  const s = n.type.schema, want = list.type.name === 'taskList' ? s.nodes.taskItem! : s.nodes.listItem!
  if (isItem(n)) return n.type === want ? n : want.create({ id: n.attrs.id, color: n.attrs.color, bg: n.attrs.bg }, n.content)
  return n.type.name === 'paragraph' ? want.create({ id: shortId() }, n) : null
}
/** 在 pos 处插入块，自动适配列表与普通容器。返回插入范围。 */
export function insertBlocks(tr: Transaction, pos: number, nodes: PMNode[], like?: PMNode | null): Range {
  const $p = tr.doc.resolve(pos), p = $p.parent, s = p.type.schema
  if (isList(p)) {
    const items = nodes.map((n) => toItem(p, n))
    if (items.every((x): x is PMNode => !!x)) { tr.insert(pos, items); return { from: pos, to: pos + Fragment.from(items).size } }
    // 列表里放不下的块：把列表从这里断开
    const i = $p.index(), at = $p.before(), out = groupItems(s, nodes, like), size = Fragment.from(out).size
    if (i === 0) { tr.insert(at, out); return { from: at, to: at + size } }
    if (i === p.childCount) { tr.insert($p.after(), out); return { from: at + p.nodeSize, to: at + p.nodeSize + size } }
    tr.split(pos, 1)
    tr.insert(pos + 1, out)
    return { from: pos + 1, to: pos + 1 + size }
  }
  const out = groupItems(s, nodes, like)
  tr.insert(pos, out)
  return { from: pos, to: pos + Fragment.from(out).size }
}
/** 散落的列表项包回列表 */
export function groupItems(s: Schema, nodes: PMNode[], like?: PMNode | null): PMNode[] {
  const out: PMNode[] = []
  let run: PMNode[] = []
  const flush = () => { if (run.length) out.push(listFor(s, run[0]!, like).create({ id: shortId() }, run)); run = [] }
  for (const n of nodes) { if (isItem(n)) { if (run.length && run[0]!.type !== n.type) flush(); run.push(n) } else { flush(); out.push(n) } }
  flush()
  return out
}

// ── 命令 ─────────────────────────────────────────────────
export function selectRange(tr: Transaction, r: Range) { return tr.setSelection(new BlockSelection(tr.doc.resolve(r.from), tr.doc.resolve(r.to))) }
export function deleteBlocks(state: EditorState, r: Range): Transaction {
  const tr = state.tr
  removeRange(tr, r.from, r.to)
  const at = Math.min(tr.mapping.map(r.from), tr.doc.content.size)
  return tr.setSelection(Selection.near(tr.doc.resolve(at), at > 0 ? -1 : 1)).scrollIntoView()
}
const reId = (n: PMNode): PMNode => {
  if (n.isText) return n
  const kids: PMNode[] = []
  n.forEach((c) => kids.push(reId(c)))
  return n.type.create('id' in n.attrs && n.type.name !== 'mention' && n.attrs.id ? { ...n.attrs, id: shortId() } : n.attrs, kids, n.marks)
}
export function duplicateBlocks(state: EditorState, r: Range): Transaction {
  const nodes = nodesIn(state.doc, r).map(reId), tr = state.tr.insert(r.to, nodes)
  return selectRange(tr, { from: r.to, to: r.to + Fragment.from(nodes).size }).scrollIntoView()
}
/** 上移 / 下移：到头时移出当前容器（例如移出折叠列表、移到列表外）。 */
export function moveBlocks(state: EditorState, r: Range, dir: -1 | 1): Transaction | null {
  const $f = state.doc.resolve(r.from), $t = state.doc.resolve(r.to), p = $f.parent, keep = state.selection
  const sib = dir < 0 ? $f.nodeBefore : $t.nodeAfter
  const first = ITEMS.has(p.type.name) ? 1 : 0
  if (sib && !(dir < 0 && $f.index() <= first)) {
    const tr = state.tr, nodes = nodesIn(state.doc, r)
    // 越过列表时，进入列表而不是整个跳过
    const to = dir < 0 ? r.from - sib.nodeSize : r.from + sib.nodeSize
    tr.delete(r.from, r.to).insert(to, nodes)
    return restore(tr, keep, r, to).scrollIntoView()
  }
  if ($f.depth < 1 || p.type.name === 'doc') return null
  let d = $f.depth
  while (d > 0 && !(isBlock($f.node(d), $f.node(d - 1), $f.index(d - 1)) || LISTS.has($f.node(d).type.name))) d--
  if (d < 1) return null
  const at = dir < 0 ? $f.before(d) : $f.after(d), tr = state.tr, nodes = nodesIn(state.doc, r)
  if (LISTS.has(p.type.name) && p.childCount === nodes.length) return moveBlocks(state, { from: $f.before(d), to: $f.after(d) }, dir)
  if (dir > 0) { const ins = insertBlocks(tr, at, nodes, p), done = tr.steps.length; removeRange(tr, r.from, r.to); const m = tr.mapping.slice(done); return selectRange(tr, { from: m.map(ins.from), to: m.map(ins.to) }).scrollIntoView() }
  removeRange(tr, r.from, r.to)
  return selectRange(tr, insertBlocks(tr, at, nodes, p)).scrollIntoView()
}
function restore(tr: Transaction, keep: Selection, r: Range, to: number): Transaction {
  if (keep instanceof TextSelection && keep.from >= r.from && keep.to <= r.to) return tr.setSelection(TextSelection.create(tr.doc, keep.anchor - r.from + to, keep.head - r.from + to))
  return selectRange(tr, { from: to, to: to + r.to - r.from })
}

export type Drop = { pos: number; side: 'before' | 'after' | 'left' | 'right' | 'in' }
/** 拖放：放到某块的上 / 下，或左 / 右侧形成分栏，或放进折叠列表。 */
export function dropBlocks(state: EditorState, r: Range | null, nodes: PMNode[], d: Drop, copy = false): Transaction | null {
  const tr = state.tr
  let target = state.doc.nodeAt(d.pos)
  if (!target || (r && !copy && d.pos >= r.from && d.pos < r.to)) return null
  const s = state.schema, src = r ? state.doc.resolve(r.from).parent : null
  if (r && copy) nodes = nodes.map(reId)
  let mark = 0, ins: Range
  if (d.side === 'left' || d.side === 'right') {
    const $t = state.doc.resolve(d.pos), col = $t.parent.type.name === 'column'
    const body = groupItems(s, nodes, src)
    if (col) {  // 目标已在分栏里：在旁边加一栏
      const at = d.side === 'left' ? $t.before() : $t.after(), node = s.nodes.column!.create({ id: shortId() }, body)
      tr.insert(at, node)
      ins = { from: at + 1, to: at + 1 + node.content.size }
    } else {
      // 来源就在目标里面（把折叠列表里的一段拖到它旁边）：先拿出来再包，否则会留下两份
      const within = !!r && !copy && r.from > d.pos && r.to < d.pos + target.nodeSize
      if (within) { removeRange(tr, r.from, r.to); target = tr.doc.nodeAt(d.pos); if (!target) return null }
      const wrapped = s.nodes.column!.create({ id: shortId() }, target), moved = s.nodes.column!.create({ id: shortId() }, body)
      const cols = s.nodes.columns!.create({ id: shortId() }, d.side === 'left' ? [moved, wrapped] : [wrapped, moved])
      tr.replaceWith(d.pos, d.pos + target.nodeSize, cols)
      const at = d.pos + 1 + (d.side === 'left' ? 0 : wrapped.nodeSize)
      ins = { from: at + 1, to: at + 1 + moved.content.size }
      if (r && !copy && !within) {
        // 目标块被重新包装，源位置在它之后的要手动加上偏移
        const shift = r.from > d.pos ? cols.nodeSize - target.nodeSize : 0, a = r.from + shift, b = r.to + shift
        const before = tr.steps.length
        removeRange(tr, a, b)
        const m = tr.mapping.slice(before)
        return selectRange(tr, { from: m.map(ins.from), to: m.map(ins.to) })
      }
      return selectRange(tr, ins)
    }
  } else if (d.side === 'in') {
    const at = d.pos + target.nodeSize - (target.type.name === 'toggle' ? 2 : 1)
    ins = insertBlocks(tr, at, nodes, src)
  } else ins = insertBlocks(tr, d.side === 'before' ? d.pos : d.pos + target.nodeSize, nodes, src)
  mark = tr.steps.length
  if (r && !copy) removeRange(tr, tr.mapping.map(r.from, 1), tr.mapping.map(r.to, -1))
  const m = tr.mapping.slice(mark)
  const a = m.map(ins.from, 1), b = m.map(ins.to, -1)
  return b > a ? selectRange(tr, { from: a, to: b }) : tr
}

// ── 转换类型 ─────────────────────────────────────────────
export interface Kind { type: string; attrs?: Record<string, unknown> }
/** 拆成「第一行文字」和「其余子块」，再按目标类型重新组装。 */
export function take(n: PMNode): { inline: Fragment; rest: PMNode[] } | null {
  const kids: PMNode[] = []
  n.forEach((c) => kids.push(c))
  switch (n.type.name) {
    case 'paragraph': case 'heading': return { inline: n.content, rest: [] }
    case 'codeBlock': return { inline: n.content, rest: [] }
    case 'mathBlock': return { inline: n.attrs.latex ? Fragment.from(n.type.schema.text(n.attrs.latex)) : Fragment.empty, rest: [] }
    case 'toggle': { const body: PMNode[] = []; kids[1]?.forEach((c) => body.push(c)); return { inline: kids[0]!.content, rest: body } }
    case 'listItem': case 'taskItem': case 'callout': case 'blockquote': return kids[0]?.isTextblock ? { inline: kids[0].content, rest: kids.slice(1) } : { inline: Fragment.empty, rest: kids }
    default: return null
  }
}
function build(s: Schema, k: Kind, n: PMNode): PMNode[] {
  const x = take(n), N = s.nodes, id = n.attrs.id || shortId()
  const keep = { id, color: n.attrs.color ?? null, bg: n.attrs.bg ?? null }
  if (!x) {  // 图片、数据库等不能改文字类型，只能被包起来
    if (k.type === 'callout' || k.type === 'blockquote') return [N[k.type]!.create({ id: shortId() }, n)]
    if (k.type === 'toggle') return [N.toggle!.create({ id: shortId(), ...k.attrs }, [N.toggleSummary!.create(), N.toggleContent!.create(null, n)])]
    return [n]
  }
  const p = (a = {}) => N.paragraph!.create({ id: shortId(), ...a }, clean(s, x.inline))
  switch (k.type) {
    case 'paragraph': return [N.paragraph!.create(keep, clean(s, x.inline)), ...x.rest]
    case 'heading': return [N.heading!.create({ ...keep, ...k.attrs }, clean(s, x.inline)), ...x.rest]
    case 'bulletList': case 'orderedList': return [N.listItem!.create(keep, [p(), ...x.rest])]
    case 'taskList': return [N.taskItem!.create({ ...keep, checked: false }, [p(), ...x.rest])]
    case 'toggle': return [N.toggle!.create({ ...keep, ...k.attrs }, [N.toggleSummary!.create(null, clean(s, x.inline)), N.toggleContent!.create(null, x.rest.length ? x.rest : para(s))])]
    case 'blockquote': return [N.blockquote!.create(keep, [p(), ...x.rest])]
    case 'callout': return [N.callout!.create({ id, icon: '💡', ...k.attrs }, [p(), ...x.rest])]
    case 'codeBlock': { const txt = [x.inline.textBetween(0, x.inline.size, '\n', (l) => l.attrs.latex ?? l.attrs.label ?? '\n'), ...x.rest.map((c) => c.textBetween(0, c.content.size, '\n'))].join('\n'); return [N.codeBlock!.create({ id, ...k.attrs }, txt ? s.text(txt) : undefined)] }
    case 'mathBlock': return [N.mathBlock!.create({ id, latex: x.inline.textBetween(0, x.inline.size, ' ') }), ...x.rest]
    default: return [n]
  }
}
/** 从代码块转出来时，换行要变成 hardBreak，否则会被当成空格 */
function clean(s: Schema, f: Fragment): Fragment {
  const out: PMNode[] = []
  f.forEach((n) => { if (n.isText && n.text!.includes('\n')) n.text!.split('\n').forEach((l, i) => { if (i) out.push(s.nodes.hardBreak!.create()); if (l) out.push(s.text(l, n.marks)) }); else out.push(n) })
  return Fragment.from(out)
}
export function turnInto(state: EditorState, r: Range, k: Kind): Transaction | null {
  const s = state.schema, $f = state.doc.resolve(r.from), p = $f.parent, nodes = nodesIn(state.doc, r), tr = state.tr
  const caret = state.selection instanceof TextSelection ? state.selection.$from.parentOffset : null
  let out: PMNode[]
  if (k.type === 'columns') {
    const n = Number(k.attrs?.count ?? 2), body = groupItems(s, nodes, p)
    out = [s.nodes.columns!.create({ id: shortId() }, Array.from({ length: n }, (_, i) => s.nodes.column!.create({ id: shortId() }, i ? [para(s)] : body)))]
  } else {
    out = nodes.flatMap((n) => build(s, k, n))
    const list = LISTS.has(k.type) ? s.nodes[k.type]! : null
    if (list && !(isList(p) && p.type === list)) {  // 连续的项合成一个列表
      const merged: PMNode[] = []
      let run: PMNode[] = []
      const flush = () => { if (run.length) merged.push(list.create({ id: shortId() }, run)); run = [] }
      for (const n of out) if (isItem(n)) run.push(n); else { flush(); merged.push(n) }
      flush()
      out = merged
    }
  }
  let from: number
  if (isList(p) && !out.every(isItem)) {  // 从列表里转出去：拆开原列表
    const i = $f.index(), all: PMNode[] = []
    p.forEach((c) => all.push(c))
    const head = all.slice(0, i), tail = all.slice(i + nodes.length), at = $f.before()
    const start = p.attrs.start && p.type.name === 'orderedList' ? { start: (p.attrs.start ?? 1) + i } : {}
    const parts = [...(head.length ? [p.type.create(p.attrs, head)] : []), ...out, ...(tail.length ? [p.type.create({ ...p.attrs, ...start, id: shortId() }, tail)] : [])]
    tr.replaceWith(at, at + p.nodeSize, parts)
    from = at + (head.length ? parts[0]!.nodeSize : 0)
  } else { tr.replaceWith(r.from, r.to, out); from = r.from }
  const size = Fragment.from(out).size
  if (caret !== null) {  // 光标留在原来的文字位置
    let found = -1
    tr.doc.nodesBetween(from, from + size, (n, pos) => { if (found < 0 && n.isTextblock) found = pos; return found < 0 })
    if (found >= 0) return tr.setSelection(TextSelection.create(tr.doc, Math.min(found + 1 + caret, found + tr.doc.nodeAt(found)!.nodeSize - 1))).scrollIntoView()
    return tr.setSelection(Selection.near(tr.doc.resolve(from)))
  }
  return selectRange(tr, { from, to: from + size })
}
export function setBlockAttr(state: EditorState, r: Range, key: string, value: unknown): Transaction {
  const tr = state.tr
  let pos = r.from
  for (const n of nodesIn(state.doc, r)) { if (key in n.attrs) tr.setNodeAttribute(pos, key, value); pos += n.nodeSize }
  return tr
}
export { reId }
