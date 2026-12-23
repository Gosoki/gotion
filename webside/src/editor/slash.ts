/** 斜杠命令与「转换为」菜单的条目。 */
import type { Editor } from '@tiptap/core'
import { Selection } from '@tiptap/pm/state'
import {
  AppWindow, AudioLines, Bookmark, CalendarClock, ChevronRight, Code, Columns2, Columns3, Database, FileText, FileUp, Heading1, Heading2, Heading3, Heading4, Image, Link2, List, ListOrdered, ListTodo, ListTree, Mic, Minus, MousePointerClick, PanelTop, Quote, RefreshCw, Sparkles,
  Shapes, Sigma, Smile, StickyNote, Table, Text, Trash2, UserRound, Video, Copy, Radical, Route, Columns4,
} from '@lucide/vue'
import { colorName } from '@/lib/colors'
import { t } from '@/lib/i18n'
import { newId, shortId } from '@/lib/ids'
import { keyLabel, pickFiles } from '@/lib/util'
import { openPage } from '@/store/nav'
import { session } from '@/store/session'
import { commit } from '@/store/tx'
import { can, createPage, databaseOp, viewLabel } from '@/store/workspace'
import { VIEW_ICONS } from '@/database/icons'
import type { ViewType } from '@/types'
import { currentRange, deleteBlocks, duplicateBlocks, setBlockAttr, turnInto, type Kind } from './blocks'
import type { EditorCtx } from './context'
import { COLORS } from './schema'
import { setOpen } from './toggles'
import { insertFiles } from './uploads'

export interface SlashItem { id: string; group: string; label: string; icon: any; keys: string; hint?: string; desc?: string; color?: string; run: (e: Editor, ctx: EditorCtx) => unknown; turn?: Kind }

export const turnKinds = (): SlashItem[] => {
  const g = t('基础'), kind = (id: string, label: string, icon: any, keys: string, turn: Kind, hint = ''): SlashItem => ({ id, group: g, label, icon, keys, hint, turn, run: (e) => apply(e, turn) })
  return [
    kind('text', t('正文'), Text, 'text paragraph plain zhengwen wenben テキスト', { type: 'paragraph' }),
    kind('h1', t('标题 1'), Heading1, 'heading h1 biaoti dabiaoti 大标题 見出し', { type: 'heading', attrs: { level: 1 } }, '#'),
    kind('h2', t('标题 2'), Heading2, 'heading h2 biaoti 中标题 見出し', { type: 'heading', attrs: { level: 2 } }, '##'),
    kind('h3', t('标题 3'), Heading3, 'heading h3 biaoti 小标题 見出し', { type: 'heading', attrs: { level: 3 } }, '###'),
    kind('h4', t('标题 4'), Heading4, 'heading h4 biaoti 見出し', { type: 'heading', attrs: { level: 4 } }, '####'),
    kind('todo', t('待办清单'), ListTodo, 'todo task check daiban renwu チェック', { type: 'taskList' }, '[]'),
    kind('bullet', t('无序列表'), List, 'bullet list wuxu liebiao 箇条書き', { type: 'bulletList' }, '-'),
    kind('number', t('有序列表'), ListOrdered, 'number ordered list youxu liebiao 番号', { type: 'orderedList' }, '1.'),
    kind('toggle', t('折叠列表'), ChevronRight, 'toggle collapse zhedie トグル', { type: 'toggle' }, '>'),
    kind('toggleh2', t('折叠标题'), ListTree, 'toggle heading zhedie biaoti トグル見出し', { type: 'toggle', attrs: { level: 2 } }, '## >'),
    kind('quote', t('引用'), Quote, 'quote yinyong 引用', { type: 'blockquote' }, '|'),
    kind('callout', t('标注'), StickyNote, 'callout note biaozhu tishi コールアウト', { type: 'callout', attrs: { icon: '💡' } }),
    kind('code', t('代码'), Code, 'code daima コード', { type: 'codeBlock' }, '```'),
  ]
}
function apply(e: Editor, k: Kind) {
  const r = currentRange(e.state)
  const tr = r && turnInto(e.state, r, k)
  if (!tr) return
  e.view.dispatch(tr)
  if (k.type === 'toggle') { const { $from } = e.state.selection; for (let d = $from.depth; d; d--) if ($from.node(d).type.name === 'toggle') setOpen($from.node(d).attrs.id, true) }
  e.view.focus()
}
/** 插入独立的块：空行直接替换，否则插到当前块后面。 */
export function insertBlock(e: Editor, json: any, caretInside = false): string {
  const id = json.attrs?.id ?? shortId(), node = { ...json, attrs: { ...json.attrs, id } }
  const { $from } = e.state.selection, r = currentRange(e.state)
  const empty = $from.parent.type.name === 'paragraph' && !$from.parent.content.size
  if (empty) {
    const depth = $from.depth, parent = $from.node(depth - 1), last = $from.index(depth - 1) === parent.childCount - 1
    const isItem = /Item$/.test(parent.type.name) && $from.index(depth - 1) === 0
    if (isItem) e.chain().insertContentAt($from.after(), node).run()
    else {
      e.chain().insertContentAt({ from: $from.before(), to: $from.after() }, last && !caretInside ? [node, p0()] : node).run()
    }
  } else e.chain().insertContentAt(r ? r.to : e.state.selection.to, node).run()
  let at = -1
  e.state.doc.descendants((n, pos) => { if (n.attrs.id === id) at = pos; return at < 0 })
  if (at >= 0) {
    const n = e.state.doc.nodeAt(at)!
    if (caretInside) { const { tr, doc } = e.state; e.view.dispatch(tr.setSelection(Selection.near(doc.resolve(at + 1)))) }
    else if (at + n.nodeSize < e.state.doc.content.size) e.commands.setTextSelection(at + n.nodeSize + 1)
  }
  e.view.focus()
  return id
}
/** 自带 id：否则 UniqueID 会把前面空块（公式、按钮）的 id 挪给它 */
const p0 = () => ({ type: 'paragraph', attrs: { id: shortId() } })
const columns = (n: number) => ({ type: 'columns', content: Array.from({ length: n }, () => ({ type: 'column', content: [p0()] })) })

/** 把「刚插入、等待填写」的块 id 记下来，节点视图挂载时自动打开输入框 */
export const justInserted = new Set<string>()
const ask = (e: Editor, json: any) => { const id = shortId(); justInserted.add(id); insertBlock(e, { ...json, attrs: { ...json.attrs, id } }) }

export function newDatabase(e: Editor, ctx: EditorCtx, view: ViewType) {
  const op = databaseOp({ parent_id: ctx.pageId, view })
  void commit(op, { undo: false })
  insertBlock(e, { type: 'database', attrs: { databaseId: op.id } })
}
export function newSubPage(e: Editor, ctx: EditorCtx, title = '', open = true): string {
  const id = createPage({ parent_id: ctx.pageId, title })
  insertBlock(e, { type: 'pageLink', attrs: { pageId: id } })
  if (open) openPage(id, ctx.openMode.value)
  return id
}
export function slashItems(ctx: EditorCtx): SlashItem[] {
  const I = (id: string, group: string, label: string, icon: any, keys: string, run: SlashItem['run'], extra: Partial<SlashItem> = {}): SlashItem => ({ id, group, label, icon, keys, run, ...extra })
  const media = t('媒体'), adv = t('高级'), db = t('数据库'), inl = t('行内'), act = t('操作'), base = t('基础')
  const file = (accept: string) => async (e: Editor) => {
    const fs = await pickFiles(accept, true)
    if (fs.length) { const g = currentRange(e.state), empty = e.state.selection.$from.parent.type.name === 'paragraph' && !e.state.selection.$from.parent.content.size; await insertFiles(e, fs, ctx.pageId, undefined, empty && g && e.state.selection.$from.depth === e.state.doc.resolve(g.from).depth + 1 ? g : { from: g?.to ?? e.state.doc.content.size, to: g?.to ?? e.state.doc.content.size }) }
  }
  const VKEYS: Record<ViewType, string> = { table: 'biaoge grid テーブル', board: 'kanban kanbans ボード カンバン', gallery: 'hualang card kapian ギャラリー', list: 'liebiao リスト', calendar: 'rili カレンダー', timeline: 'shijianxian gantt gantetu タイムライン', chart: 'tubiao graph pie bar グラフ', form: 'biaodan wenjuan survey フォーム', feed: 'dongtai xinxiliu フィード', map: 'ditu didian weizhi 地図 マップ', dashboard: 'yibiaopan dash baobiao ダッシュボード' }
  const views: ViewType[] = ['table', 'board', 'gallery', 'list', 'calendar', 'timeline', 'map', 'chart', 'dashboard', 'form', 'feed']
  const color = (k: 'color' | 'bg') => [null, ...COLORS].map((c) => I(`${k}-${c ?? 'default'}`, k === 'color' ? t('文字颜色') : t('背景颜色'), c ? colorName(c) : k === 'color' ? t('默认颜色') : t('默认背景'), Shapes, `${k === 'color' ? 'color yanse wenzi 文字色' : 'background beijing 背景色'} ${c ?? 'default'}`, (e) => { const r = currentRange(e.state); if (r) e.view.dispatch(setBlockAttr(e.state, r, k, c)) }, { color: c ? `var(--${k === 'color' ? 'c' : 'b'}-${c})` : 'var(--bg)' }))
  return [
    ...(session.ai ? [I('ai', 'AI', t('用 AI 写'), Sparkles, 'ai write xiezuo gpt 書く', (e) => window.dispatchEvent(new CustomEvent('gotion:ai', { detail: e })), { hint: keyLabel('mod+j') })] : []),
    ...turnKinds(),
    ...(can(ctx.pageId, 'edit') ? [I('page', base, t('页面'), FileText, 'page subpage yemian ziyemian ページ', (e) => newSubPage(e, ctx), { desc: t('在此页下新建子页面') })] : []),
    I('divider', base, t('分割线'), Minus, 'divider hr line fengexian 区切り', (e) => insertBlock(e, { type: 'horizontalRule' }), { hint: '---' }),
    I('table', base, t('简单表格'), Table, 'table simple biaoge 表', (e) => insertBlock(e, { type: 'table', content: [0, 1, 2].map((r) => ({ type: 'tableRow', content: [0, 1, 2].map(() => ({ type: r ? 'tableCell' : 'tableHeader', attrs: { colwidth: [180] }, content: [p0()] })) })) }, true)),
    I('link', base, t('链接到页面'), Link2, 'link page lianjie リンク', (e) => { e.commands.insertContent('[[') }, { hint: '[[' }),
    I('image', media, t('图片'), Image, 'image picture photo tupian 画像', file('image/*')),
    I('video', media, t('视频'), Video, 'video shipin 動画', file('video/*')),
    I('audio', media, t('音频'), AudioLines, 'audio yinpin 音声', file('audio/*')),
    I('record', media, t('录音'), Mic, 'record audio meeting luyin huiyi zhuanxie transcribe 録音 会議', (e) => void import('@/ai/recorder').then((m) => m.startRecording(e, ctx.pageId)), { desc: session.stt ? t('录完自动转成文字') : undefined }),
    I('file', media, t('文件'), FileUp, 'file attachment wenjian fujian ファイル', file('')),
    I('bookmark', media, t('网页书签'), Bookmark, 'bookmark web shuqian ブックマーク', (e) => ask(e, { type: 'bookmark' })),
    I('embed', media, t('嵌入网页'), AppWindow, 'embed iframe youtube bilibili figma map qianru 埋め込み', (e) => ask(e, { type: 'embed' })),
    ...(can(ctx.pageId, 'edit') ? views : []).map((v) => I(`db-${v}`, db, t('{view}视图', { view: viewLabel(v) }), VIEW_ICONS[v], `database ${v} shujuku データベース ${viewLabel(v)} ${VKEYS[v]}`, (e) => newDatabase(e, ctx, v))),
    I('db-linked', db, t('引用已有数据库'), Database, 'linked database view yinyong shujuku リンク', (e) => ask(e, { type: 'database' })),
    I('columns2', adv, t('两栏'), Columns2, 'columns 2 fenlan 列', (e) => insertBlock(e, columns(2), true)),
    I('columns3', adv, t('三栏'), Columns3, 'columns 3 fenlan 列', (e) => insertBlock(e, columns(3), true)),
    I('columns4', adv, t('四栏'), Columns4, 'columns 4 fenlan 列', (e) => insertBlock(e, columns(4), true)),
    I('tabs', adv, t('标签页'), PanelTop, 'tabs biaoqianye タブ', (e) => insertBlock(e, { type: 'tabs', content: [1, 2].map((n) => ({ type: 'tab', attrs: { label: t('标签 {n}', { n }) }, content: [p0()] })) }, true)),
    I('synced', adv, t('同步块'), RefreshCw, 'synced block tongbu 同期', (e) => ask(e, { type: 'syncedBlock', attrs: { docId: newId(), pageId: ctx.pageId } }), { desc: t('多处显示同一份内容') }),
    I('toc', adv, t('目录'), ListTree, 'toc table of contents mulu 目次', (e) => insertBlock(e, { type: 'toc' })),
    I('breadcrumb', adv, t('面包屑'), Route, 'breadcrumb mianbaoxie パンくず', (e) => insertBlock(e, { type: 'breadcrumb' })),
    I('button', adv, t('按钮'), MousePointerClick, 'button template anniu ボタン', (e) => ask(e, { type: 'button', attrs: { label: t('新按钮') } }), { desc: t('一键插入模板、新建条目') }),
    I('math', adv, t('公式块'), Sigma, 'math equation latex katex gongshi 数式', (e) => ask(e, { type: 'mathBlock' }), { hint: '$$' }),
    I('mermaid', adv, t('Mermaid 图'), Shapes, 'mermaid diagram flowchart liuchengtu 図', (e) => insertBlock(e, { type: 'codeBlock', attrs: { language: 'mermaid' }, content: [{ type: 'text', text: `flowchart LR\n  A[${t('想法¦流程图')}] --> B{${t('可行？¦流程图')}}\n  B -- ${t('是¦流程图')} --> C[${t('动手¦流程图')}]\n  B -- ${t('否¦流程图')} --> A` }] })),
    I('mention', inl, t('提及成员'), UserRound, 'mention person at renyuan メンション', (e) => e.commands.insertContent('@'), { hint: '@' }),
    I('date', inl, t('日期与提醒'), CalendarClock, 'date reminder riqi tixing 日付', (e) => e.commands.insertContent([{ type: 'mention', attrs: { kind: 'date', start: new Date().toLocaleDateString('sv'), uid: shortId() } }, { type: 'text', text: ' ' }])),
    I('emoji', inl, t('表情'), Smile, 'emoji biaoqing 絵文字', (e) => window.dispatchEvent(new CustomEvent('gotion:emoji', { detail: e }))),
    I('imath', inl, t('行内公式'), Radical, 'inline math gongshi 数式', (e) => e.commands.insertContent([{ type: 'mathInline', attrs: { latex: '' } }]), { hint: '$$…$$' }),
    I('dup', act, t('创建副本'), Copy, 'duplicate copy fuben 複製', (e) => { const r = currentRange(e.state); if (r) e.view.dispatch(duplicateBlocks(e.state, r)) }),
    I('del', act, t('删除'), Trash2, 'delete remove shanchu 削除', (e) => { const r = currentRange(e.state); if (r) e.view.dispatch(deleteBlocks(e.state, r)) }),
    ...color('color'), ...color('bg'),
  ]
}
export { colorName } from '@/lib/colors'
