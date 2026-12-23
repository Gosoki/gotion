import type { Editor } from '@tiptap/core'
import { AlignLeft, ArrowDown, ArrowUp, Columns2, Copy, Database, FileOutput, Link2, MessageSquarePlus, Palette, Repeat2, Trash2, ClipboardCopy } from '@lucide/vue'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { copyText, keyLabel } from '@/lib/util'
import { copyLink } from '@/store/pageMenu'
import { commit } from '@/store/tx'
import { toast, type MenuItem } from '@/store/ui'
import { currentRange, deleteBlocks, duplicateBlocks, groupItems, moveBlocks, nodesIn, setBlockAttr, take, turnInto } from './blocks'
import type { EditorCtx } from './context'
import { toMarkdown } from './markdown'
import { COLORS } from './schema'
import { colorName, insertBlock, turnKinds } from './slash'
import { source, toDatabase } from './toDatabase'
import { kids } from '@/store/records'
import { can } from '@/store/workspace'

export function blockMenu(e: Editor, ctx: EditorCtx, onComment: () => void, extra: MenuItem[] = []): MenuItem[] {
  const r = currentRange(e.state)
  if (!r) return []
  const nodes = nodesIn(e.state.doc, r), first = nodes[0]!, n = nodes.length
  const go = (f: () => any) => () => { const tr = f(); if (tr) e.view.dispatch(tr); e.view.focus() }
  const data = !can(ctx.pageId, 'edit') ? null : n === 1 || /Item$/.test(first.type.name) ? source(e, r) : null
  const styled = 'color' in first.attrs && first.type.name !== 'callout', alignable = nodes.some((x) => 'align' in x.attrs && x.type.name !== 'image')
  const ro = !e.isEditable
  const color = (k: 'color' | 'bg', c: string | null): MenuItem => ({ label: c ? colorName(c) : k === 'color' ? t('默认颜色') : t('默认背景'), color: c ? `var(--${k === 'color' ? 'c' : 'b'}-${c})` : k === 'color' ? 'var(--fg)' : 'var(--bg)', checked: (first.attrs[k] ?? null) === c, run: go(() => setBlockAttr(e.state, currentRange(e.state)!, k, c)) })
  if (ro) return [{ icon: Link2, label: t('复制块链接'), run: () => copyLink(ctx.pageId, first.attrs.id) }, { icon: ClipboardCopy, label: t('复制为 Markdown'), run: () => copyText(toMarkdown({ content: nodes.map((x) => x.toJSON()) })) }]
  return [
    ...(n > 1 ? [{ title: t('已选 {n} 个块', { n }) }] : []),
    ...extra,
    { icon: Repeat2, label: t('转换为'), children: [
      ...turnKinds().map((k): MenuItem => ({ icon: k.icon, label: k.label, run: go(() => turnInto(e.state, currentRange(e.state)!, k.turn!)) })),
      ...(can(ctx.pageId, 'edit') ? [{ icon: FileOutput, label: t('子页面'), run: () => toPage(e, ctx) }] : []),
    ] },
    ...(data ? [{ icon: Database, label: t('转成数据库'), run: () => toDatabase(e, ctx, data) }] : []),
    { icon: Palette, label: t('颜色'), disabled: !styled, children: [{ title: t('文字颜色') }, color('color', null), ...COLORS.map((c) => color('color', c)), { title: t('背景颜色') }, color('bg', null), ...COLORS.map((c) => color('bg', c))] },
    { icon: Columns2, label: t('分栏'), children: [2, 3, 4].map((c) => ({ label: t('{n} 栏', { n: c }), run: go(() => turnInto(e.state, currentRange(e.state)!, { type: 'columns', attrs: { count: c } })) })) },
    ...(alignable ? [{ icon: AlignLeft, label: t('对齐'), children: ([[null, t('左对齐')], ['center', t('居中')], ['right', t('右对齐')]] as const).map(([v, label]) => ({ label, checked: (first.attrs.align ?? null) === v, run: go(() => setBlockAttr(e.state, currentRange(e.state)!, 'align', v)) })) }] : []),
    { divider: true },
    { icon: Link2, label: t('复制块链接'), run: () => copyLink(ctx.pageId, first.attrs.id) },
    { icon: ClipboardCopy, label: t('复制为 Markdown'), run: async () => { await copyText(toMarkdown({ content: nodes.map((x) => x.toJSON()) })); toast(t('已复制')) } },
    { icon: Copy, label: t('创建副本'), hint: keyLabel('mod+d'), run: go(() => duplicateBlocks(e.state, currentRange(e.state)!)) },
    { icon: ArrowUp, label: t('上移'), hint: keyLabel('mod+shift+↑'), keep: true, run: go(() => moveBlocks(e.state, currentRange(e.state)!, -1)) },
    { icon: ArrowDown, label: t('下移'), hint: keyLabel('mod+shift+↓'), keep: true, run: go(() => moveBlocks(e.state, currentRange(e.state)!, 1)) },
    { icon: MessageSquarePlus, label: t('评论'), hint: keyLabel('mod+shift+m'), run: onComment },
    { divider: true },
    { icon: Trash2, label: t('删除'), hint: 'Del', danger: true, run: go(() => deleteBlocks(e.state, currentRange(e.state)!)) },
  ]
}
/** 选中的块变成一个子页面：第一行作标题，其余成为正文。第一行放不进标题的东西（图片、提及、链接）留在正文里。 */
function toPage(e: Editor, ctx: EditorCtx) {
  const r = currentRange(e.state)!, nodes = nodesIn(e.state.doc, r), id = newId()
  const head = /^(codeBlock|mathBlock)$/.test(nodes[0]!.type.name) ? null : take(nodes[0]!)
  const title = head ? head.inline.textBetween(0, head.inline.size, ' ', ' ').trim() : ''
  let lossy = title.length > 200
  head?.inline.forEach((x) => { if (!x.isText || x.marks.some((m) => m.type.name === 'link')) lossy = true })
  const kept = head ? [...(lossy ? [e.schema.nodes.paragraph!.create({ id: shortId() }, head.inline)] : []), ...head.rest, ...nodes.slice(1)] : nodes
  const rest = groupItems(e.schema, kept, e.state.doc.resolve(r.from).parent).map((x) => x.toJSON())
  void commit({ op: 'page.create', id, kind: 'page', parent_id: ctx.pageId, title: title.slice(0, 200), position: posBetween(kids(ctx.pageId).at(-1)?.position, null), content: { type: 'doc', content: rest.length ? rest : [{ type: 'paragraph' }] } }, { undo: false })
  e.view.dispatch(deleteBlocks(e.state, r))
  const { $from } = e.state.selection
  if ($from.parent.isTextblock && !$from.parent.content.size) insertBlock(e, { type: 'pageLink', attrs: { pageId: id } })
  else e.commands.insertContentAt(Math.min(r.from, e.state.doc.content.size), { type: 'pageLink', attrs: { pageId: id, id: shortId() } })
}
