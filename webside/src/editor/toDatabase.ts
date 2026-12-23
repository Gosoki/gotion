/** 正文里随手画的表格、列的清单，直接变成数据库：列类型按内容猜，页面链接保留，清单的下级内容成为条目正文。 */
import type { Editor } from '@tiptap/core'
import type { Node } from '@tiptap/pm/model'
import { TableMap } from '@tiptap/pm/tables'
import { AUTO_COLORS } from '@/lib/colors'
import { Selection } from '@tiptap/pm/state'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { plain } from '@/database/links'
import { fromText, guess, Pool } from '@/database/values'
import { rec } from '@/store/records'
import { commit } from '@/store/tx'
import { databaseOp, defaultOptions } from '@/store/workspace'
import { toast } from '@/store/ui'
import type { Op, Prop } from '@/types'
import type { Range } from './blocks'
import type { EditorCtx } from './context'

const isList = (n: Node) => ['bulletList', 'orderedList', 'taskList'].includes(n.type.name)
/** 光标所在的表格或清单（选中清单里的一项也算整个清单） */
export function source(e: Editor, r: Range): { pos: number; node: Node } | null {
  const node = e.state.doc.nodeAt(r.from)
  if (node?.type.name === 'table' || (node && isList(node))) return { pos: r.from, node }
  const $p = e.state.doc.resolve(r.from)
  return $p.depth && isList($p.parent) ? { pos: $p.before(), node: $p.parent } : null
}
/** 单元格文字，页面链接写成 [[id]] */
function textOf(n: Node): string {
  const lines: string[] = []
  n.descendants((b) => {
    if (!b.isTextblock) return true
    let s = ''
    b.forEach((c) => { s += c.type.name === 'mention' ? (c.attrs.kind === 'page' ? `[[${c.attrs.id}]]` : c.attrs.kind === 'date' ? c.attrs.start ?? '' : c.attrs.kind === 'emoji' ? `:${c.attrs.label ?? ''}:` : `@${c.attrs.label ?? ''}`) : c.type.name === 'hardBreak' ? '\n' : c.text ?? '' })
    lines.push(s)
    return false
  })
  return lines.join('\n').trim()
}
type Row = { title: string; props: Record<string, any>; content?: any[] }
function fromTable(n: Node): { props: Partial<Prop>[]; rows: Row[] } {
  const grid: string[][] = [], head = n.firstChild ? Array.from({ length: n.firstChild.childCount }, (_, i) => n.firstChild!.child(i)).every((c) => c.type.name === 'tableHeader') : false
  // 合并过的单元格：竖着合并的每行都填上同样的值，横着合并的只填第一列，后面的列才不会错位
  const map = TableMap.get(n)
  for (let y = 0; y < map.height; y++) grid.push(Array.from({ length: map.width }, (_, x) => {
    const at = map.map[y * map.width + x]!, c = map.findCell(at)
    return c.left === x && !(head && y && !c.top) ? textOf(n.nodeAt(at)!) : ''
  }))
  const names = head ? grid.shift()!.map(plain) : [], width = Math.max(...grid.map((l) => l.length), names.length, 1), pool = new Pool(), used = new Set<string>()
  const props = Array.from({ length: width }, (_, i): Prop => {
    let name = names[i]?.trim() || (i ? t('列 {n}', { n: i + 1 }) : t('名称'))
    for (let k = 2, base = name; used.has(name); k++) name = `${base} ${k}`
    used.add(name)
    const base = { id: i ? shortId() : 'title', name: name.slice(0, 200), database_id: '', position: '' }
    if (!i) return { ...base, type: 'title', config: {} } as Prop
    const vals = grid.map((l) => l[i]?.trim() ?? '').filter(Boolean), g = guess(vals), uniq = [...new Set(vals)]
    // 反复出现的短词：做成单选，后面好分组
    if (g.type === 'text' && vals.length >= 4 && uniq.length <= vals.length / 2 && uniq.every((x) => x.length <= 20 && !/\[\[|\n/.test(x))) return { ...base, type: 'select', config: { options: uniq.map((x, k) => ({ id: shortId(), name: x, color: AUTO_COLORS[k % AUTO_COLORS.length]! })) } } as Prop
    return { ...base, ...g } as Prop
  })
  const rows = grid.filter((l) => l.some((x) => x.trim())).map((l): Row => ({ title: plain(l[0] ?? '').replace(/\n/g, ' '), props: Object.fromEntries(props.slice(1).map((p, i) => [p.id, fromText(p, l[i + 1] ?? '', pool)]).filter(([, v]) => v !== undefined && v !== null && v !== '')) }))
  return { props, rows }
}
function fromList(n: Node): { props: Partial<Prop>[]; rows: Row[] } {
  const props: Partial<Prop>[] = [{ id: 'title', name: t('名称'), type: 'title' }], opts = defaultOptions.status(), st = shortId(), rows: Row[] = []
  if (n.type.name === 'taskList') props.push({ id: st, name: t('状态'), type: 'status', config: { options: opts } })
  n.forEach((x) => {
    const rest: any[] = []
    x.forEach((c, _, i) => { if (i || !c.isTextblock) rest.push(c.toJSON()) })
    const title = x.firstChild?.isTextblock ? plain(textOf(x.type.create(null, x.firstChild))) : ''
    if (title || rest.length) rows.push({ title: title.replace(/\n/g, ' '), props: n.type.name === 'taskList' ? { [st]: opts.find((o) => o.group === (x.attrs.checked ? 'done' : 'todo'))!.id } : {}, ...(rest.length ? { content: rest } : {}) })
  })
  return { props, rows }
}

export function toDatabase(e: Editor, ctx: EditorCtx, s: { pos: number; node: Node }) {
  const { props, rows } = s.node.type.name === 'table' ? fromTable(s.node) : fromList(s.node)
  // 名字取它上面最近的标题，没有就用页面的标题
  let title = ''
  e.state.doc.nodesBetween(0, s.pos, (n) => { if (n.type.name === 'heading') title = n.textContent; return !n.isTextblock })
  const db = databaseOp({ parent_id: ctx.pageId, properties: props, title: (title || rec.get(ctx.pageId)?.title || '').slice(0, 200) })
  let at: string | null = null
  const ops: Op[] = [db, ...rows.map((r): Op => ({ op: 'page.create', id: newId(), db_id: db.id, title: r.title, position: (at = posBetween(at, null)), props: r.props, ...(r.content ? { content: { type: 'doc', content: r.content } } : {}) }))]
  void commit(ops, { undo: false })
  const end = s.pos + s.node.nodeSize, { database, paragraph } = e.schema.nodes, tr = e.state.tr, last = end >= e.state.doc.content.size
  tr.replaceWith(s.pos, end, [database!.create({ id: shortId(), databaseId: db.id }), ...(last ? [paragraph!.create({ id: shortId() })] : [])])
  e.view.dispatch(tr.setSelection(Selection.near(tr.doc.resolve(s.pos + 1))))
  toast(t('已转成数据库，共 {n} 条', { n: rows.length }))
}
