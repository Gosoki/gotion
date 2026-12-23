/**
 * 文档结构。节点名与属性是与后端 app/render.py、app/markdown_in.py 的约定，改名要两边一起改。
 * 属性默认值尽量用 null：Yjs 不存 null，文档更小。
 */
import { Extension, InputRule, Mark, mergeAttributes, Node, textblockTypeInputRule, wrappingInputRule, type Attribute, type Extensions, type NodeViewRenderer } from '@tiptap/core'
import CodeBlockLowlight from '@tiptap/extension-code-block-lowlight'
import { TaskItem, TaskList } from '@tiptap/extension-list'
import { TableKit } from '@tiptap/extension-table'
import UniqueID from '@tiptap/extension-unique-id'
import StarterKit from '@tiptap/starter-kit'
import { createLowlight } from 'lowlight'
import type { MarkType, Node as PMNode } from '@tiptap/pm/model'
import { newId, shortId } from '@/lib/ids'
import { columnResize } from './columns'
import { SugBlocks, SugDel, SugIns } from './suggesting'
import { setOpen } from './toggles'
import { pageIdOf } from '@/lib/links'

export const lowlight = createLowlight()
let grammars: Promise<void> | undefined
/** 语法高亮规则较大，单独成块：文档里有代码块时先等它，其余情况空闲时再下载。 */
export const loadGrammars = () => (grammars ??= import('./grammars').then((m) => lowlight.register(m.grammars), () => { grammars = undefined }))
export const COLORS = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red'] as const

const kebab = (s: string) => s.replace(/[A-Z]/g, (c) => '-' + c.toLowerCase())
/** 属性 ↔ data-* 双向映射，保证编辑器内外复制粘贴不丢信息。 */
function attr(name: string, def: unknown = null, kind: 'str' | 'num' | 'bool' | 'json' = 'str'): Record<string, Attribute> {
  const d = 'data-' + kebab(name)
  return {
    [name]: {
      default: def,
      parseHTML: (el: HTMLElement) => {
        const v = el.getAttribute(d)
        if (v === null) return def
        if (kind === 'num') return Number(v)
        if (kind === 'bool') return v === 'true'
        if (kind === 'json') { try { return JSON.parse(v) } catch { return def } }
        return v
      },
      renderHTML: (a: Record<string, unknown>) => (a[name] === null || a[name] === undefined || a[name] === def ? {} : { [d]: kind === 'json' ? JSON.stringify(a[name]) : String(a[name]) }),
    },
  }
}
const attrs = (...a: Record<string, Attribute>[]) => () => Object.assign({}, ...a)
type Views = Partial<Record<string, NodeViewRenderer>>

/** 只有属性、没有可编辑内容的块。 */
const atom = (name: string, a: () => Record<string, Attribute>, extra: { parse?: any[]; inline?: boolean } = {}) => Node.create({
  name, group: extra.inline ? 'inline' : 'block', inline: !!extra.inline, atom: true, selectable: true, draggable: false,
  addAttributes: a,
  parseHTML: () => [{ tag: `[data-type="${name}"]`, priority: 80 }, ...(extra.parse ?? [])],
  renderHTML: ({ HTMLAttributes }) => [extra.inline ? 'span' : 'div', mergeAttributes({ 'data-type': name }, HTMLAttributes)],
})
/** 装着其他块的容器。 */
const box = (name: string, content: string, a: () => Record<string, Attribute>, extra: { parse?: any[]; group?: string; cls?: string; defining?: boolean; isolating?: boolean } = {}) => Node.create({
  name, content, group: extra.group ?? 'block', defining: extra.defining ?? true, isolating: extra.isolating ?? false,
  addAttributes: a,
  parseHTML: () => [{ tag: `[data-type="${name}"]`, priority: 80 }, ...(extra.parse ?? [])],
  renderHTML: ({ HTMLAttributes }) => ['div', mergeAttributes({ 'data-type': name, class: extra.cls ?? name }, HTMLAttributes), 0],
})

export const Callout = box('callout', 'block+', attrs(attr('icon', '💡'), attr('color')), { parse: [{ tag: 'aside' }] })
export const Column = box('column', 'block+', () => ({ width: { default: null, parseHTML: (e: HTMLElement) => Number(e.dataset.width) || null, renderHTML: (a: any) => (a.width ? { 'data-width': a.width, style: `flex-grow:${a.width}` } : {}) } }), { group: '', isolating: true }).extend({
  // 自己管 DOM：拖动调宽时直接改样式，不能让 ProseMirror 当成内容变化重画
  addNodeView: () => ({ node }) => {
    const dom = document.createElement('div')
    const paint = (n: PMNode) => { dom.dataset.type = 'column'; dom.className = 'column'; dom.style.flexGrow = n.attrs.width ? String(n.attrs.width) : ''; if (n.attrs.id) dom.dataset.id = n.attrs.id }
    paint(node)
    return { dom, contentDOM: dom, update: (n) => { if (n.type.name !== 'column') return false; paint(n); return true }, ignoreMutation: (m) => m.type === 'attributes' }
  },
})
export const Columns = box('columns', 'column+', () => ({}), { defining: false }).extend({ addProseMirrorPlugins: () => [columnResize()] })
export const Tab = box('tab', 'block+', attrs(attr('label', '')), { group: '', isolating: true })
export const Tabs = box('tabs', 'tab+', () => ({}))
export const ToggleSummary = Node.create({
  name: 'toggleSummary', content: 'inline*', defining: true, selectable: false,
  parseHTML: () => [{ tag: 'summary' }, { tag: '[data-type="toggleSummary"]' }],
  renderHTML: () => ['summary', 0],
})
export const ToggleContent = Node.create({
  name: 'toggleContent', content: 'block*', selectable: false,
  parseHTML: () => [{ tag: '[data-type="toggleContent"]' }],
  renderHTML: () => ['div', { 'data-type': 'toggleContent', class: 'toggle-content' }, 0],
})
export const Toggle = Node.create({
  name: 'toggle', group: 'block', content: 'toggleSummary toggleContent', defining: true,
  addAttributes: attrs(attr('level', null, 'num'), attr('open', null, 'bool')),
  parseHTML: () => [{
    tag: 'details',
    // 外部 HTML 的 <details> 没有内容包裹层，补上才符合结构
    contentElement: (node) => {
      const el = node as HTMLElement
      if (el.querySelector(':scope > [data-type="toggleContent"]')) return el
      const out = el.cloneNode(false) as HTMLElement, body = document.createElement('div')
      body.dataset.type = 'toggleContent'
      const s = el.querySelector(':scope > summary') ?? document.createElement('summary')
      for (const c of [...el.childNodes]) if (c !== s) body.append(c.cloneNode(true))
      out.append(s.cloneNode(true), body)
      return out
    },
  }],
  renderHTML: ({ HTMLAttributes }) => ['details', mergeAttributes({ open: 'true' }, HTMLAttributes), 0],
})
export const MathBlock = atom('mathBlock', attrs(attr('latex', '')))
export const MathInline = atom('mathInline', attrs(attr('latex', '')), { inline: true })
const media = attrs(attr('src'), attr('name'), attr('caption'), attr('width', null, 'num'), attr('align'), attr('size', null, 'num'))
export const Image = atom('image', () => ({ ...media(), ...attr('crop', null, 'json') }), { parse: [{ tag: 'img[src]', getAttrs: (e: HTMLElement) => { const src = e.getAttribute('src') ?? ''; return /^(https?:|\/api\/files\/)/.test(src) ? { src, name: e.getAttribute('alt') || null } : false } }] })
export const Video = atom('video', media, { parse: [{ tag: 'video[src]', getAttrs: (e: HTMLElement) => ({ src: e.getAttribute('src') }) }] })
export const Audio = atom('audio', media, { parse: [{ tag: 'audio[src]', getAttrs: (e: HTMLElement) => ({ src: e.getAttribute('src') }) }] })
export const FileBlock = atom('file', media)
export const Embed = atom('embed', attrs(attr('url'), attr('height', null, 'num'), attr('caption')), { parse: [{ tag: 'iframe[src^="https://"]', getAttrs: (e: HTMLElement) => ({ url: e.getAttribute('src') }) }] })
export const Bookmark = atom('bookmark', attrs(attr('url'), attr('title'), attr('description'), attr('image'), attr('icon'), attr('caption')))
// was：合并条目时原来指向谁，撤销合并要用
export const PageLink = atom('pageLink', attrs(attr('pageId'), attr('was')))
export const DatabaseBlock = atom('database', attrs(attr('databaseId'), attr('hostId')))
export const SyncedBlock = atom('syncedBlock', attrs(attr('docId'), attr('pageId'), attr('was')))
export const Toc = atom('toc', attrs(attr('color')))
export const Breadcrumb = atom('breadcrumb', () => ({}))
export const ButtonBlock = atom('button', attrs(attr('label', ''), attr('icon'), attr('actions', null, 'json')))
export const Mention = atom('mention', attrs(attr('kind', 'user'), attr('id'), attr('label'), attr('start'), attr('end'), attr('remind'), attr('uid'), attr('was')), {
  inline: true, parse: [{ tag: 'a[href*="/p/"]', priority: 70, getAttrs: (e: HTMLElement) => { const id = pageIdOf(e.getAttribute('href') ?? ''); return id ? { kind: 'page', id } : false } }],
})

const colorMark = (name: 'color' | 'highlight') => Mark.create({
  name,
  excludes: name,
  addAttributes: () => ({ color: { default: null } }),
  parseHTML: () => (name === 'color' ? [{ tag: 'span[data-color]', getAttrs: (e: HTMLElement) => ({ color: e.dataset.color }) }] : [{ tag: 'mark', getAttrs: (e: HTMLElement) => ({ color: e.dataset.color ?? 'yellow' }) }]),
  renderHTML: ({ mark }) => [name === 'color' ? 'span' : 'mark', { 'data-color': mark.attrs.color, class: `${name === 'color' ? 'c' : 'h'}-${mark.attrs.color}` }, 0],
})
/**
 * 成对符号 → 行内格式。自带规则要求前面是空格，而中日文标点和正文之间没有空格，
 * 「重点是**这句**」就转不了；这里只要求前面不是同一个符号或英文字母数字。
 */
function markRule(m: string, ch: string, type: MarkType, attrs?: Record<string, unknown>): InputRule {
  const e = (x: string) => x.replace(/[*]/g, '\\*'), k = e(m), c = e(ch)
  return new InputRule({
    find: new RegExp(`(?:^|[^${c}\\w])(${k}(?=[^\\s${c}])([^${c}]*[^\\s${c}])${k})$`),
    handler: ({ state: { tr }, range, match }) => {
      if (match[0].includes('%leaf%')) return null
      const n = m.length, end = range.to - n, from = range.to - match[1]!.length, len = match[2]!.length
      tr.delete(end, range.to).delete(from, from + n).addMark(from, from + len, type.create(attrs)).removeStoredMark(type)
    },
  })
}
export const Color = colorMark('color')
export const Highlight = colorMark('highlight').extend({
  addInputRules() { return [markRule('==', '=', this.type, { color: 'yellow' })] },
})

/** 块级通用属性：文字色、背景色、缩进、对齐。 */
const BLOCK_STYLE = ['paragraph', 'heading', 'listItem', 'taskItem', 'blockquote', 'toggle']
const BlockStyle = Extension.create({
  name: 'blockStyle',
  addGlobalAttributes: () => [
    { types: BLOCK_STYLE, attributes: {
      color: { default: null, keepOnSplit: false, parseHTML: (e: HTMLElement) => e.dataset.fg ?? null, renderHTML: (a: any) => (a.color ? { 'data-fg': a.color } : {}) },
      bg: { default: null, keepOnSplit: false, parseHTML: (e: HTMLElement) => e.dataset.bg ?? null, renderHTML: (a: any) => (a.bg ? { 'data-bg': a.bg } : {}) },
    } },
    { types: ['paragraph', 'heading'], attributes: {
      indent: { default: null, parseHTML: (e: HTMLElement) => Number(e.dataset.indent) || null, renderHTML: (a: any) => (a.indent ? { 'data-indent': a.indent } : {}) },
      align: { default: null, parseHTML: (e: HTMLElement) => e.dataset.align ?? (['center', 'right'].includes(e.style.textAlign) ? e.style.textAlign : null), renderHTML: (a: any) => (a.align ? { 'data-align': a.align } : {}) },
    } },
  ],
})
export const ID_TYPES = ['paragraph', 'heading', 'toggle', 'bulletList', 'orderedList', 'taskList', 'listItem', 'taskItem', 'blockquote', 'callout', 'codeBlock', 'horizontalRule', 'mathBlock', 'image', 'video', 'audio', 'file', 'embed', 'bookmark', 'table', 'columns', 'column', 'pageLink', 'database', 'syncedBlock', 'toc', 'breadcrumb', 'button', 'tabs', 'tab']

const InputRules = Extension.create({
  name: 'gotionInputRules',
  priority: 1000,  // 先于 StarterKit 自带的规则（它把 > 当引用）
  addInputRules() {
    const s = this.editor.schema.nodes
    return [
      markRule('**', '*', this.editor.schema.marks.bold!), markRule('__', '_', this.editor.schema.marks.bold!), markRule('*', '*', this.editor.schema.marks.italic!), markRule('~~', '~', this.editor.schema.marks.strike!),
      textblockTypeInputRule({ find: /^(#{1,4})\s$/, type: s.heading!, getAttributes: (m) => ({ level: m[1]!.length }) }),
      // 与 Notion 一致：> 是折叠列表，| 或 " 是引用
      new InputRule({ find: /^(?:>|》)\s$/, handler: ({ state, range }) => {
        const $f = state.doc.resolve(range.from)
        if ($f.parent.type.name !== 'paragraph' && $f.parent.type.name !== 'heading') return null
        const level = $f.parent.type.name === 'heading' ? $f.parent.attrs.level : null, rest = $f.parent.content.cut(range.to - $f.start())
        const id = shortId(), node = s.toggle!.create({ level, id }, [s.toggleSummary!.create(null, rest), s.toggleContent!.create(null, s.paragraph!.create())])
        state.tr.replaceWith($f.before(), $f.after(), node)
        setOpen(id, true)  // 刚建好就展开，回车直接写里面的内容
        state.tr.setSelection((state.selection.constructor as any).near(state.tr.doc.resolve($f.before() + 2)))
      } }),
      wrappingInputRule({ find: /^(?:[|"“”])\s$/, type: s.blockquote! }),
      new InputRule({ find: /^(?:\$\$|￥￥)\s$/, handler: ({ state, range }) => { const $f = state.doc.resolve(range.from); if ($f.parent.type.name === 'paragraph' && $f.parent.childCount <= 1) state.tr.replaceWith($f.before(), $f.after(), s.mathBlock!.create({ id: shortId() })) } }),
      // 行内公式用双 $：单 $ 会把「$5 和 $10」误当公式
      new InputRule({ find: /\$\$([^$\s](?:[^$]*[^$\s])?)\$\$$/, handler: ({ state, range, match }) => { const from = range.from + match[0].indexOf('$'); state.tr.replaceWith(from, range.to, s.mathInline!.create({ latex: match[1] })) } }),
      new InputRule({ find: /->$/, handler: ({ state, range }) => { state.tr.insertText('→', range.from, range.to) } }),
      wrappingInputRule({ find: /^(?:\[\s?\]|【】)\s$/, type: s.taskItem!, getAttributes: () => ({ checked: false }) }),
      wrappingInputRule({ find: /^[•・]\s$/, type: s.bulletList! }),
      wrappingInputRule({ find: /^(\d+)[、）]\s?$/, type: s.orderedList!, getAttributes: (m) => ({ start: Number(m[1]) }) }),
    ]
  },
})

/** 协作文档里只给自己新建的块补 id；别人的改动由对方负责。 */
export function schemaExtensions(o: { views?: Views; editable?: boolean; isRemote?: (tr: any) => boolean } = {}): Extensions {
  const v = o.views ?? {}
  const view = <T extends Node>(n: T): T => (v[n.name] ? (n.extend({ addNodeView: () => v[n.name]! }) as T) : n)
  return [
    StarterKit.configure({
      undoRedo: false, codeBlock: false, dropcursor: false, trailingNode: false, heading: false, link: { openOnClick: false, autolink: true, defaultProtocol: 'https', HTMLAttributes: { rel: 'noopener nofollow', target: null } },
      code: { HTMLAttributes: { spellcheck: 'false' } }, listKeymap: false,
    }),
    HeadingNode, view(CodeBlock), TaskList, TaskItem.extend({ addNodeView: () => taskView }).configure({ nested: true }),
    TableKit.configure({ table: { resizable: o.editable !== false, cellMinWidth: 60, lastColumnResizable: true, HTMLAttributes: { class: 'tbl' } } }),
    CellStyle, ...[Callout, Columns, Column, Tabs, Tab, Toggle, ToggleSummary, ToggleContent, MathBlock, MathInline, Image, Video, Audio, FileBlock, Embed, Bookmark, PageLink, DatabaseBlock, SyncedBlock, Toc, Breadcrumb, ButtonBlock, Mention].map(view),
    Color, Highlight, SugIns, SugDel, SugBlocks, BlockStyle, InputRules,
    UniqueID.configure({ types: ID_TYPES, generateID: () => shortId(), filterTransaction: o.isRemote ? (tr) => !o.isRemote!(tr) : null, updateDocument: o.editable !== false }),
  ]
}
const HeadingNode = Node.create({
  name: 'heading', group: 'block', content: 'inline*', defining: true,
  addAttributes: () => ({ level: { default: 1, rendered: false } }),
  parseHTML: () => [1, 2, 3, 4, 5, 6].map((l) => ({ tag: `h${l}`, attrs: { level: Math.min(l, 4) } })),
  renderHTML: ({ node, HTMLAttributes }) => [`h${node.attrs.level}`, HTMLAttributes, 0],
})
const CodeBlock = CodeBlockLowlight.extend({
  addAttributes() { return { ...this.parent?.(), ...attr('caption'), ...attr('wrap', null, 'bool'), ...attr('view') } },
}).configure({ lowlight, defaultLanguage: null, exitOnTripleEnter: false })
/** 表格单元格底色 */
const CellStyle = Extension.create({
  name: 'cellStyle',
  addGlobalAttributes: () => [{ types: ['tableCell', 'tableHeader'], attributes: { bg: { default: null, parseHTML: (e: HTMLElement) => e.dataset.bg ?? null, renderHTML: (a: any) => (a.bg ? { 'data-bg': a.bg } : {}) } } }],
})
/** 待办项用原生 DOM 渲染：长清单里比组件快得多。 */
const taskView: NodeViewRenderer = ({ node, getPos, editor }) => {
  const li = document.createElement('li'), boxEl = document.createElement('button'), body = document.createElement('div')
  li.dataset.type = 'taskItem'
  boxEl.className = 'todo-box'
  boxEl.contentEditable = 'false'
  boxEl.type = 'button'
  boxEl.setAttribute('role', 'checkbox')
  li.append(boxEl, body)
  let cur = node
  const paint = () => {
    li.dataset.checked = String(!!cur.attrs.checked)
    boxEl.setAttribute('aria-checked', String(!!cur.attrs.checked))
    for (const [k, d] of [['id', 'id'], ['color', 'fg'], ['bg', 'bg']] as const) if (cur.attrs[k]) li.dataset[d] = cur.attrs[k]; else delete li.dataset[d]
  }
  boxEl.onmousedown = (e) => e.preventDefault()
  boxEl.onclick = () => {
    const pos = (getPos as () => number | undefined)()
    if (editor.isEditable && pos !== undefined) editor.view.dispatch(editor.state.tr.setNodeAttribute(pos, 'checked', !cur.attrs.checked))
  }
  paint()
  return { dom: li, contentDOM: body, update: (n) => { if (n.type !== cur.type) return false; cur = n; paint(); return true }, ignoreMutation: (m) => m.type !== 'selection' && !body.contains(m.target) && m.target !== body, stopEvent: (e) => e.target === boxEl && e.type !== 'dragstart' }
}

/** 复制出来的块要换新 id；同步块、内嵌数据库保持指向原对象。 */
export function freshIds(json: any): any {
  if (Array.isArray(json)) return json.map(freshIds)
  const out = { ...json }
  if (out.attrs?.id && out.type !== 'mention') out.attrs = { ...out.attrs, id: shortId() }
  if (out.type === 'mention' && out.attrs?.uid) out.attrs = { ...out.attrs, uid: shortId() }
  if (out.content) out.content = out.content.map(freshIds)
  return out
}
export const newDocId = newId
