/** 键盘行为与整块选择。 */
import { Extension, type Editor } from '@tiptap/core'
import { Plugin, PluginKey, Selection, TextSelection } from '@tiptap/pm/state'
import { Decoration, DecorationSet } from '@tiptap/pm/view'
import { isChangeOrigin } from '@tiptap/extension-collaboration'
import { goToNextCell } from '@tiptap/pm/tables'
import { redo as globalRedo, undo as globalUndo } from '@/store/tx'
import { BlockSelection, blockAt, currentRange, deleteBlocks, duplicateBlocks, isItem, isList, moveBlocks, selectRange, setBlockAttr, turnInto, nodesIn } from './blocks'
import { isOpen, setOpen } from './toggles'

export interface KeyOptions { onTitle: () => void; onLink: () => void; onComment: () => void; onMenu: () => void; onAi: () => void; lastColor: () => { mark: 'color' | 'highlight'; color: string } | null }
const run = (e: Editor, tr: any) => { if (!tr) return false; e.view.dispatch(tr); return true }
const inTable = (e: Editor) => e.isActive('table')

export const Keys = Extension.create<KeyOptions>({
  name: 'gotionKeys',
  priority: 900,
  addOptions: () => ({ onTitle() {}, onLink() {}, onComment() {}, onMenu() {}, onAi() {}, lastColor: () => null }),
  addKeyboardShortcuts() {
    const e = this.editor, o = this.options
    const range = () => currentRange(e.state)
    const turn = (type: string, attrs?: any) => () => { const r = range(); return !!r && run(e, turnInto(e.state, r, { type, attrs })) }
    const move = (d: -1 | 1) => () => { const r = range(); return !!r && (run(e, moveBlocks(e.state, r, d)) || true) }
    const indent = (d: 1 | -1) => () => {
      const { state } = e, { $from } = state.selection
      if (inTable(e) && !(state.selection instanceof BlockSelection)) return goToNextCell(d)(state, e.view.dispatch) || (d > 0 && e.chain().addRowAfter().goToNextCell().run())
      if (e.isActive('codeBlock') && state.selection instanceof TextSelection) return d > 0 ? e.commands.insertContent('  ') : outdentCode(e)
      const item = $from.node($from.depth - 1)?.type.name
      if (item === 'listItem' || item === 'taskItem') { if (d > 0) e.commands.sinkListItem(item); else e.commands.liftListItem(item); return true }
      const r = range()
      if (!r) return true
      const nodes = nodesIn(state.doc, r), first = nodes[0]!
      if (isItem(first)) { const t = first.type.name; e.commands.setTextSelection({ from: r.from + 2, to: r.to - 2 }); if (d > 0) e.commands.sinkListItem(t); else e.commands.liftListItem(t); return true }
      const $f = state.doc.resolve(r.from), prev = $f.nodeBefore
      if (d > 0 && prev?.type.name === 'toggle') {  // 缩进到上面的折叠列表里
        const at = r.from - 2, tr = state.tr, size = r.to - r.from
        tr.delete(r.from, r.to).insert(at, nodes)
        setOpen(prev.attrs.id, true)
        const s = state.selection
        return run(e, s instanceof TextSelection ? tr.setSelection(TextSelection.create(tr.doc, s.anchor - 2, s.head - 2)) : selectRange(tr, { from: at, to: at + size }))
      }
      if (d < 0 && !first.attrs.indent && $f.parent.type.name === 'toggleContent') {  // 移出折叠列表
        const at = $f.after($f.depth - 1), tail = $f.parent.content.cut(r.to - $f.start()), tr = state.tr
        if (tail.size) return true  // 后面还有内容时不移出，避免顺序被打乱
        tr.insert(at, nodes).delete(r.from, r.to)
        const s = state.selection, shift = at - r.from - (r.to - r.from)
        return run(e, s instanceof TextSelection ? tr.setSelection(TextSelection.create(tr.doc, s.anchor + shift, s.head + shift)) : tr)
      }
      const cur = Number(first.attrs.indent ?? 0), next = Math.max(0, Math.min(8, cur + d))
      return 'indent' in first.attrs && next !== cur ? run(e, setBlockAttr(state, r, 'indent', next || null).setMeta('keepSel', true)) : true
    }
    return {
      'Mod-z': () => { if (!e.commands.undo()) globalUndo(); return true },
      'Mod-Shift-z': () => { if (!e.commands.redo()) globalRedo(); return true },
      'Mod-y': () => { if (!e.commands.redo()) globalRedo(); return true },
      Tab: indent(1), 'Shift-Tab': indent(-1),
      'Mod-Shift-ArrowUp': move(-1), 'Mod-Shift-ArrowDown': move(1),
      'Mod-d': () => { const r = range(); return !!r && run(e, duplicateBlocks(e.state, r)) },
      'Mod-Alt-0': turn('paragraph'), 'Mod-Alt-1': turn('heading', { level: 1 }), 'Mod-Alt-2': turn('heading', { level: 2 }), 'Mod-Alt-3': turn('heading', { level: 3 }),
      'Mod-Alt-4': turn('taskList'), 'Mod-Alt-5': turn('bulletList'), 'Mod-Alt-6': turn('orderedList'), 'Mod-Alt-7': turn('toggle'), 'Mod-Alt-8': turn('codeBlock'), 'Mod-Alt-9': turn('blockquote'),
      'Mod-k': () => { if (e.state.selection.empty && !e.isActive('link')) return false; o.onLink(); return true },
      'Mod-Shift-m': () => { o.onComment(); return true },
      'Mod-/': () => { const r = range(); if (!r) return false; run(e, selectRange(e.state.tr, r)); o.onMenu(); return true },
      'Mod-j': () => { o.onAi(); return true },
      'Mod-Shift-h': () => { const c = o.lastColor(); return !!c && e.commands.toggleMark(c.mark, { color: c.color }) },
      'Mod-Shift-e': () => { const { from, to, empty } = e.state.selection; if (empty) return false; return e.commands.insertContentAt({ from, to }, { type: 'mathInline', attrs: { latex: e.state.doc.textBetween(from, to, ' ') } }) },
      'Mod-Alt-t': () => {  // 有展开的就全部收起，否则全部展开
        const l: { id: string; def: boolean }[] = []
        e.state.doc.descendants((n) => { if (n.type.name === 'toggle') l.push({ id: n.attrs.id, def: n.attrs.open === true }); return !n.isTextblock })
        const on = !l.some((x) => isOpen(x.id, x.def))
        for (const x of l) setOpen(x.id, on)
        return l.length > 0
      },
      'Mod-Enter': () => {
        const { $from } = e.state.selection
        for (let d = $from.depth; d > 0; d--) {
          const n = $from.node(d)
          if (n.type.name === 'taskItem') return run(e, e.state.tr.setNodeAttribute($from.before(d), 'checked', !n.attrs.checked))
          if (n.type.name === 'toggle') { setOpen(n.attrs.id, !isOpen(n.attrs.id, n.attrs.open === true)); return true }
          if (n.type.name === 'codeBlock') return e.commands.exitCode()
        }
        const b = blockAt($from)
        return !!b && e.chain().insertContentAt(b.end, { type: 'paragraph' }).setTextSelection(b.end + 1).run()
      },
      'Mod-a': () => {
        const s = e.state.selection, $f = s.$from
        if (s instanceof BlockSelection) return run(e, selectRange(e.state.tr, { from: 0, to: e.state.doc.content.size }))
        if (!$f.parent.isTextblock) return false
        if (s.from > $f.start() || s.to < $f.end()) return run(e, e.state.tr.setSelection(TextSelection.create(e.state.doc, $f.start(), $f.end())))
        const r = range()
        return !!r && run(e, selectRange(e.state.tr, r))
      },
      Escape: () => { const r = range(); if (!r || e.state.selection instanceof BlockSelection) return false; return run(e, selectRange(e.state.tr, r)) },
      Enter: () => {
        const { $from, empty } = e.state.selection, { schema, tr } = e.state
        if ($from.parent.type === schema.nodes.toggleSummary && empty) {
          const t = $from.node(-1), at = $from.before($from.depth - 1)
          if ($from.parentOffset === 0 && $from.parent.content.size) return e.chain().insertContentAt(at, { type: 'paragraph' }).run()
          const rest = $from.parent.content.cut($from.parentOffset), first = t.child(1).firstChild
          // 展开着、里面第一行就是空的：直接进去写
          if (!rest.size && isOpen(t.attrs.id, t.attrs.open === true) && first?.type.name === 'paragraph' && !first.content.size) return run(e, tr.setSelection(TextSelection.create(tr.doc, $from.after() + 2)).scrollIntoView())
          tr.delete($from.pos, $from.end())
          if (isOpen(t.attrs.id, t.attrs.open === true)) { const p = tr.mapping.map($from.after()) + 1; tr.insert(p, schema.nodes.paragraph!.create(null, rest)); return run(e, tr.setSelection(TextSelection.create(tr.doc, p + 1)).scrollIntoView()) }
          if (!t.textContent && t.childCount && !t.child(1).textContent) { const r = currentRange(e.state); return !!r && run(e, turnInto(e.state, r, { type: 'paragraph' })) }
          const p = tr.mapping.map(at + t.nodeSize), node = schema.nodes.toggle!.create({ level: null }, [schema.nodes.toggleSummary!.create(null, rest), schema.nodes.toggleContent!.create(null, schema.nodes.paragraph!.create())])
          tr.insert(p, node)
          return run(e, tr.setSelection(TextSelection.create(tr.doc, p + 2)).scrollIntoView())
        }
        // 折叠列表最后的空行按回车：跳出
        if (empty && $from.parent.type.name === 'paragraph' && !$from.parent.content.size && $from.node(-1)?.type.name === 'toggleContent' && $from.node(-1).childCount > 1 && $from.index(-1) === $from.node(-1).childCount - 1) {
          const after = $from.after(-2)
          tr.insert(after, schema.nodes.paragraph!.create()).delete($from.before(), $from.after())
          return run(e, tr.setSelection(TextSelection.create(tr.doc, tr.mapping.map(after, -1) + 1)).scrollIntoView())
        }
        return false
      },
      Backspace: () => {
        const { $from, empty } = e.state.selection
        if (!empty || $from.parentOffset > 0 || !$from.parent.isTextblock) return false
        const t = $from.parent.type.name, r = range()
        if (!r) return false
        if ($from.parent.attrs.indent) return run(e, setBlockAttr(e.state, r, 'indent', $from.parent.attrs.indent - 1 || null))
        if (t === 'heading' || t === 'codeBlock') return run(e, turnInto(e.state, r, { type: 'paragraph' }))
        if (t === 'toggleSummary') return run(e, turnInto(e.state, r, { type: 'paragraph' }))
        const up = $from.node(-1)?.type.name, first = $from.index(-1) === 0
        if (first && (up === 'callout' || up === 'blockquote')) { const b = $from.before(-1); return run(e, turnInto(e.state, { from: b, to: $from.after(-1) }, { type: 'paragraph' })) }
        if (first && (up === 'listItem' || up === 'taskItem')) { const li = blockAt(e.state.doc.resolve($from.before(-1))); return li ? (e.commands.liftListItem(up) || run(e, turnInto(e.state, { from: li.pos, to: li.end }, { type: 'paragraph' }))) : false }
        // 前面是图片、数据库这类块：先选中它，避免误删
        const prev = e.state.doc.resolve($from.before()).nodeBefore
        if (prev && prev.isAtom && !prev.isText) {
          const at = $from.before() - prev.nodeSize
          if (!$from.parent.content.size) { const tr = e.state.tr.delete($from.before(), $from.after()); return run(e, selectRange(tr, { from: at, to: at + prev.nodeSize })) }
          return run(e, selectRange(e.state.tr, { from: at, to: at + prev.nodeSize }))
        }
        if (prev?.type.name === 'toggle' || prev?.type.name === 'columns') { const at = $from.before() - prev.nodeSize; return run(e, selectRange(e.state.tr, { from: at, to: at + prev.nodeSize })) }
        return false
      },
      ArrowUp: () => {
        const s = e.state.selection
        if (s instanceof BlockSelection || !s.empty || s.$from.before(1) !== 0 || !e.view.endOfTextblock('up')) return false
        const first = s.$from.depth === 1 || s.$from.pos <= 4
        if (first) { o.onTitle(); return true }
        return false
      },
    }
  },
  addProseMirrorPlugins() {
    const editor = this.editor
    return [new Plugin({
      key: new PluginKey('blockSelection'),
      // 选中整块时别人的改动到了：协作插件只会按文字选区恢复，这里换回整块选区，否则接着按退格会误删
      appendTransaction: (trs, old, st) => {
        const s = st.selection
        if (!(old.selection instanceof BlockSelection) || s instanceof BlockSelection || s.empty || !trs.some((x) => isChangeOrigin(x))) return null
        return st.tr.setSelection(BlockSelection.between(st.doc, s.from, s.to) ?? Selection.near(s.$to, -1)).setMeta('addToHistory', false)
      },
      // 编辑区没有焦点时整块选区没了：浏览器里还留着旧选区，下次点进来光标放不下去
      view: () => ({ update: (view, old) => {
        if (!(old.selection instanceof BlockSelection) || view.state.selection instanceof BlockSelection || view.hasFocus()) return
        const d = getSelection()
        if (d?.anchorNode && view.dom.contains(d.anchorNode)) d.removeAllRanges()
      } }),
      props: {
        decorations: (state) => {
          const s = state.selection
          if (!(s instanceof BlockSelection)) return null
          const out: Decoration[] = []
          let pos = s.from
          for (const n of nodesIn(state.doc, s)) { out.push(Decoration.node(pos, pos + n.nodeSize, { class: 'bsel' })); pos += n.nodeSize }
          return DecorationSet.create(state.doc, out)
        },
        attributes: (state): Record<string, string> => (state.selection instanceof BlockSelection ? { class: 'block-mode' } : {}),
        handleTextInput: (view) => view.state.selection instanceof BlockSelection,
        handleKeyDown: (view, ev) => {
          const s = view.state.selection
          if (!(s instanceof BlockSelection)) return false
          const { doc } = view.state, k = ev.key, go = (sel: Selection | null) => { ev.preventDefault(); if (sel) view.dispatch(view.state.tr.setSelection(sel).scrollIntoView()); return true }
          if ((k === 'ArrowUp' || k === 'ArrowDown') && !ev.metaKey && !ev.ctrlKey && !ev.altKey) {
            const up = k === 'ArrowUp'
            if (ev.shiftKey) {
              const one = nodesIn(doc, s).length === 1, head = one ? up : s.fromHead
              if (head) { const p = up ? s.$from.nodeBefore : s.$from.nodeAfter; return go(p ? new BlockSelection(doc.resolve(s.from + (up ? -p.nodeSize : p.nodeSize)), s.$to, true) : null) }
              const p = up ? s.$to.nodeBefore : s.$to.nodeAfter
              return go(p ? new BlockSelection(s.$from, doc.resolve(s.to + (up ? -p.nodeSize : p.nodeSize)), false) : null)
            }
            return go(step(doc, s, up))
          }
          if (k === 'ArrowRight' || k === 'Enter') {
            if (ev.metaKey || ev.ctrlKey) return false
            const n = s.$from.nodeAfter
            if (n?.isAtom || n?.type.name === 'codeBlock' && k === 'ArrowRight') { if (k === 'Enter' && n.isAtom) { const at = s.to; view.dispatch(view.state.tr.insert(at, view.state.schema.nodes.paragraph!.create())); view.dispatch(view.state.tr.setSelection(TextSelection.create(view.state.doc, at + 1))); ev.preventDefault(); return true } }
            return go(Selection.near(doc.resolve(s.to), -1))
          }
          if (k === 'Backspace' || k === 'Delete') { ev.preventDefault(); if (editor.isEditable) view.dispatch(deleteBlocks(view.state, s)); return true }
          if (k === 'Escape') { ev.preventDefault(); ev.stopPropagation(); view.dispatch(view.state.tr.setSelection(Selection.near(s.$to, -1))); view.dom.blur(); return true }
          return false
        },
      },
    })]
  },
})
/** 整块选择时上下移动：先同级，再进出容器 */
function step(doc: any, s: BlockSelection, up: boolean): Selection | null {
  const $e = up ? s.$from : s.$to, n = up ? $e.nodeBefore : $e.nodeAfter
  if (n) {
    let from = up ? $e.pos - n.nodeSize : $e.pos, node = n
    while (isList(node)) { const c = up ? node.lastChild! : node.firstChild!; from = up ? from + node.nodeSize - 1 - c.nodeSize : from + 1; node = c }
    return new BlockSelection(doc.resolve(from), doc.resolve(from + node.nodeSize))
  }
  for (let d = $e.depth; d > 0; d--) {
    const pos = up ? $e.before(d) : $e.after(d), $p = doc.resolve(pos), near = up ? $p.nodeBefore : $p.nodeAfter
    if (near) return step(doc, new BlockSelection($p, $p), up)
  }
  return null
}
function outdentCode(e: Editor) {
  const { $from } = e.state.selection, txt = $from.parent.textContent, line = txt.lastIndexOf('\n', $from.parentOffset - 1) + 1, m = /^ {1,2}/.exec(txt.slice(line))
  if (m) e.view.dispatch(e.state.tr.delete($from.start() + line, $from.start() + line + m[0].length))
  return true
}
