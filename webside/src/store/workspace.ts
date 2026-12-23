/** 工作区：加载、实时事件、数据库数据、常用操作。 */
import { computed, reactive } from 'vue'
import { get, post, put } from '@/lib/api'
import { cacheGet, cacheSet } from '@/lib/cache'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { debounce } from '@/lib/util'
import type { Op, Page, Prop, Role, View, ViewType, WsInfo } from '@/types'
import { addPeople, ancestors, bulk, dbs, dbState, dropPage, dropProp, dropView, extraRoles, kids, putPage, putProp, putView, rec, resetRecords, treeIds, ws } from './records'
import { publicView } from './nav'
import { session } from './session'
import { resetBacklinks } from './backlinks'
import { connect, disconnect, onConnected, onMessage, subscribe } from './socket'
import { absorb, clearHistory, commit, pump, reapply, resumeQueue } from './tx'
import { toast, toastError } from './ui'

const RANK: Record<Role, number> = { view: 1, comment: 2, content: 3, edit: 4, full: 5 }
export { extraRoles }
export function roleOf(id: string): Role {
  if (publicView.value) return 'view'
  if (extraRoles[id]) return extraRoles[id]!
  const p = rec.get(id)
  if (p?.db_id) return ws.roles[p.db_id] ?? (rec.has(p.db_id) ? 'full' : 'view')
  return ws.roles[id] ?? 'full'
}
export const can = (id: string, need: Role) => RANK[roleOf(id)] >= RANK[need]

// ── 加载 ─────────────────────────────────────────────────
/** at：发出请求的时刻。这之后本地改过或实时收到的记录更新，不用快照里的覆盖。 */
function applyBoot(b: any, at: number) {
  bulk(at, () => putBoot(b))
  reapply()
}
function putBoot(b: any) {
  const fresh = new Set<string>(b.pages.map((p: Page) => p.id))
  for (const id of [...treeIds]) if (!fresh.has(id) && !rec.get(id)?.trashed_at) dropPage(id)
  for (const p of [...b.pages, ...b.rows]) putPage(p)
  Object.assign(ws, { info: b.workspace, members: b.members, emojis: b.emojis ?? [], groups: b.groups, teamspaces: b.teamspaces, favorites: b.favorites, recents: b.recents, sharedRows: b.shared_rows, roles: b.roles, unread: b.unread, loaded: true })
}
let current = ''
export async function openWorkspace(id: string) {
  if (current === id && ws.loaded) return
  current = id
  resetRecords()
  resetBacklinks()
  clearHistory()
  connect(id)  // 先连上再取快照：两者之间别人的改动会从实时通道补来，不会漏
  localStorage.setItem('gotion:last-ws', id)
  const key = `boot:${session.user!.id}:${id}`
  // 先用上次的快照立即出画面，再用服务端数据校正
  const cached = await cacheGet<any>(key)
  if (current !== id) return
  if (cached) applyBoot(cached, 0)
  await resumeQueue()
  try {
    const at = performance.now(), b = await get(`/workspaces/${id}/boot`)
    if (current !== id) return
    applyBoot(b, at)
    void cacheSet(key, b)
  } catch (e) {
    if (!cached && current === id) { current = ''; disconnect(); throw e }
  }
  void pump()
}
/** 设过条目规则的数据库：权限有变时，看得到哪些行要重新问服务端。自己的权限变了也要重取：能看到的列可能不同 */
const guarded = new Set<string>()
export const refreshBoot = debounce(async () => {
  if (!current) return
  try {
    const at = performance.now(), b = await get(`/workspaces/${current}/boot`)
    if (b.workspace.id !== current) return
    const was = new Map([...dbs.keys()].map((id) => [id, roleOf(id)]))
    applyBoot(b, at)
    void cacheSet(`boot:${session.user!.id}:${current}`, b)
    for (const [id, d] of dbs) if (d.state.status === 'ready' && (guarded.has(id) || was.get(id) !== roleOf(id) || rec.get(id)?.settings?.row_access)) loadDatabase(id, true).catch(() => {})
  } catch (e) { if ((e as any).status === 404) location.href = '/' }
}, 250)

const loading = new Map<string, Promise<void>>()
/** 加载数据库的结构与全部行（分批）。已加载过则直接返回，除非 force。 */
export function loadDatabase(id: string, force = false): Promise<void> {
  const d = dbState(id)
  if (!force && d.state.status === 'ready') return Promise.resolve()
  const run = loading.get(id)
  if (run) return run
  const p = (async () => {
    if (d.state.status !== 'ready') d.state.status = 'loading'
    const key = `db:${session.user?.id}:${id}`
    if (d.state.status === 'loading') {
      const c = await cacheGet<any>(key)
      if (c) { Object.assign(extraRoles, c.roles); bulk(0, () => applyDatabase(id, c)); reapply(); d.state.status = 'ready' }
    }
    try {
      let at = performance.now()
      const began = at, b = await get(`/databases/${id}`)
      const rows: Page[] = [...b.rows], roles = { ...b.roles }
      Object.assign(extraRoles, b.roles)
      if (b.page.settings?.row_access) guarded.add(id)
      else guarded.delete(id)
      addPeople(b.people)
      bulk(at, () => applyDatabase(id, b, true))
      reapply()
      d.state.status = 'ready'
      d.state.partial = !!b.cursor
      let cursor = b.cursor
      while (cursor) {
        at = performance.now()
        const more: { rows: Page[]; cursor: string | null; people?: []; roles?: Record<string, Role> } = await get(`/databases/${id}/rows?after=${encodeURIComponent(cursor)}`)
        addPeople(more.people)
        Object.assign(extraRoles, Object.assign(roles, more.roles))
        bulk(at, () => more.rows.forEach(putPage))
        rows.push(...more.rows)
        cursor = more.cursor
      }
      const alive = new Set(rows.map((r) => r.id))
      bulk(began, () => { for (const r of [...d.rows]) if (!alive.has(r)) dropPage(r) })
      reapply()
      d.state.partial = false
      d.state.loadedAt = Date.now()
      if (rows.length <= 5000) void cacheSet(key, { page: b.page, props: b.props, views: b.views, rows, roles })
    } catch (e) {
      if (d.state.status !== 'ready') d.state.status = 'error'
      if (!(e as any).offline) throw e
    } finally { loading.delete(id) }
  })()
  loading.set(id, p)
  return p
}
function applyDatabase(id: string, b: { page?: Page; props: Prop[]; views: View[]; rows: Page[] }, prune = false) {
  const d = dbState(id)
  if (b.page) putPage(b.page)
  if (d.state.status === 'idle') d.state.status = 'loading'
  if (prune) {
    const ps = new Set(b.props.map((p) => p.id)), vs = new Set(b.views.map((v) => v.id))
    for (const k of [...d.props.keys()]) if (!ps.has(k)) dropProp(d, k)
    for (const k of [...d.views.keys()]) if (!vs.has(k)) dropView(d, k)
  }
  b.props.forEach(putProp)
  b.views.forEach(putView)
  b.rows.forEach(putPage)
}
/** 组件使用：加载 + 订阅实时更新，返回清理函数。 */
export function useDatabase(id: string, quiet = false): () => void {
  const off = subscribe(`db:${id}`)
  loadDatabase(id).catch(quiet ? () => {} : toastError)
  return off
}

// ── 零散页面信息（提及、关联等引用到的页面）──────────────
const wanted = new Set<string>()
const missing = reactive(new Set<string>())
const lookup = debounce(async () => {
  const ids = [...wanted]
  wanted.clear()
  for (let i = 0; i < ids.length; i += 1000) {
    const part = ids.slice(i, i + 1000)
    try {
      const got: Page[] = await post('/pages/lookup', { ids: part })
      const ok = new Set(got.map((p) => p.id))
      got.forEach((p) => { if (!rec.has(p.id)) putPage(p) })
      part.forEach((x) => { if (!ok.has(x)) missing.add(x) })
    } catch { /* 离线：保持占位，重连后会再查 */ }
  }
}, 30)
/** 取页面；本地没有就排队去查。undefined = 查询中，null = 不存在或无权限。 */
export function page(id: string | undefined | null): Page | undefined | null {
  if (!id) return null
  const p = rec.get(id)
  if (p) return p
  if (missing.has(id)) return null
  if (!wanted.has(id)) { wanted.add(id); lookup() }
  return undefined
}
export const pageTitle = (p?: Page | null) => p?.title || (p?.kind === 'database' ? t('未命名数据库') : t('无标题'))

// ── 实时事件 ─────────────────────────────────────────────
export const discussionBus = new Set<(m: { page_id: string; id: string; discussion: any }) => void>()
export const noticeBus = new Set<(n: any) => void>()
onMessage((m) => {
  if (m.type === 'records') absorb(m)
  else if (m.type === 'reload') loadDatabase(m.database_id, true).catch(() => {})
  else if (m.type === 'perms' || m.type === 'members' || m.type === 'session') refreshBoot()
  else if (m.type === 'workspace') Object.assign(ws.info ?? {}, m.workspace)
  else if (m.type === 'emojis') ws.emojis = m.emojis
  else if (m.type === 'discussion') for (const f of discussionBus) f(m)
  else if (m.type === 'removed' && m.workspace_id === ws.info?.id || m.type === 'workspace_deleted') location.href = '/'
  else if (m.type === 'notification' && m.workspace_id === ws.info?.id) { ws.unread++; for (const f of noticeBus) f(m.notification) }
})
onConnected((again) => {
  void pump()
  if (!again) return
  refreshBoot()
  for (const [id, d] of dbs) if (d.state.status === 'ready' && d.rows.size + d.views.size) loadDatabase(id, true).catch(() => {})
})

// ── 常用操作 ─────────────────────────────────────────────
export interface Place { parent_id?: string | null; teamspace_id?: string | null; db_id?: string | null }
export const placeKey = (p: Place) => p.parent_id ?? (p.teamspace_id ? `ts:${p.teamspace_id}` : 'me')
export const lastPos = (p: Place) => kids(placeKey(p)).at(-1)?.position

export function createPage(o: Partial<Page> & Place & { content?: any; markdown?: string } = {}): string {
  const id = newId()
  void commit({ op: 'page.create', id, kind: 'page', title: '', position: posBetween(lastPos(o), null), ...o }, { label: t('新建页面') })
  return id
}
export const defaultOptions = {
  status: () => [
    { id: shortId(), name: t('未开始'), color: 'gray', group: 'todo' }, { id: shortId(), name: t('进行中'), color: 'blue', group: 'doing' }, { id: shortId(), name: t('已完成'), color: 'green', group: 'done' },
  ],
}
export function databaseOp(o: Partial<Page> & Place & { view?: ViewType; properties?: Partial<Prop>[]; views?: Partial<View>[] } = {}): Op & { id: string } {
  const { view = 'table', properties, views, ...rest } = o
  const id = rest.id ?? newId()
  const props = properties ?? [
    { id: 'title', name: t('名称'), type: 'title' as const }, { id: shortId(), name: t('标签'), type: 'multi_select' as const, config: { options: [] } },
    ...(view === 'board' || view === 'chart' ? [{ id: shortId(), name: t('状态'), type: 'status' as const, config: { options: defaultOptions.status() } }] : []),
    ...(view === 'calendar' || view === 'timeline' ? [{ id: shortId(), name: t('日期'), type: 'date' as const }] : []),
  ]
  let last: string | null = null
  const placed = props.map((p) => ({ config: {}, ...p, position: (last = posBetween(last, null)) }))
  const st = placed.find((p) => p.type === 'status'), dt = placed.find((p) => p.type === 'date')
  const cfg = view === 'board' && st ? { group: { prop: st.id } } : (view === 'calendar' || view === 'timeline') && dt ? { date: dt.id } : view === 'chart' && st ? { chart: { type: 'bar', x: st.id, y: 'count' } } : {}
  return {
    op: 'page.create', kind: 'database', title: '', position: posBetween(lastPos(rest), null), ...rest, id, properties: placed,
    views: views?.map((v, i) => ({ id: newId(), config: {}, position: posSeq(i), ...v })) ?? [{ id: newId(), name: viewLabel(view), type: view, config: cfg, position: 'V' }],
  }
}
const posSeq = (i: number) => String.fromCharCode(65 + i) + 'V'
export const viewLabel = (v: ViewType) => ({ table: t('表格'), board: t('看板'), list: t('列表'), gallery: t('画廊'), calendar: t('日历'), timeline: t('时间线'), chart: t('图表'), form: t('表单'), feed: t('动态¦视图'), map: t('地图'), dashboard: t('仪表盘') })[v]

export function trashPages(ids: string[], onUndo?: () => void) {
  const first = rec.get(ids[0]!)
  void commit(ids.map((id) => ({ op: 'page.trash', id })), { label: t('移到回收站') })
  toast(ids.length > 1 ? t('已将 {n} 个页面移到回收站', { n: ids.length }) : t('「{name}」已移到回收站', { name: pageTitle(first) }), {
    action: { label: t('撤销'), run: () => { void commit(ids.map((id) => ({ op: 'page.restore', id })), { undo: false }); onUndo?.() } },
  })
}
export function duplicatePage(id: string): string {
  const p = rec.get(id), nid = newId()
  const sib = p?.db_id ? [] : kids(p?.parent_id ?? (p?.teamspace_id ? `ts:${p.teamspace_id}` : 'me'))
  const next = sib[sib.findIndex((x) => x.id === id) + 1]
  void commit({ op: 'page.duplicate', id, new_id: nid, title: p?.title ? `${p.title} (1)` : '', position: p?.db_id ? undefined : posBetween(p?.position, next?.position) }, { label: t('复制') })
  return nid
}
export async function toggleFavorite(id: string) {
  const on = !ws.favorites.some((f) => f.page_id === id)
  const position = posBetween(ws.favorites.at(-1)?.position, null)
  ws.favorites = on ? [...ws.favorites, { page_id: id, position }] : ws.favorites.filter((f) => f.page_id !== id)
  await put(`/pages/${id}/favorite`, { on, position }).catch(toastError)
}
const visit = debounce((id: string) => { void put(`/pages/${id}/visit`).catch(() => {}) }, 1200)
export function recordVisit(id: string) {
  ws.recents = [{ page_id: id, visited_at: Date.now() }, ...ws.recents.filter((r) => r.page_id !== id)].slice(0, 30)
  visit(id)
}
/** 某页面最终归属：团队空间 / 私人 / 他人分享。 */
export function rootOf(id: string): Page | undefined { return ancestors(id)[0] ?? rec.get(id) }
/** 直接分享给我、但上级对我不可见的页面。 */
export const sharedRoots = computed(() => {
  const out: Page[] = []
  for (const id of treeIds) {
    const p = rec.get(id)
    if (!p || p.trashed_at || p.archived_at) continue
    const orphan = p.parent_id ? !rec.has(p.parent_id) : p.teamspace_id ? !ws.teamspaces.some((x) => x.id === p.teamspace_id) : p.owner_id !== session.user?.id
    if (orphan) out.push(p)
  }
  for (const id of ws.sharedRows) { const p = rec.get(id); if (p && !p.trashed_at && !p.archived_at && !(p.db_id && rec.has(p.db_id))) out.push(p) }
  return out
})
export const currentWs = (): WsInfo | null => ws.info

/** 工作区关掉导出后，只有管理员还能导出 */
export const canExport = () => !ws.info?.settings?.no_export || ['owner', 'admin'].includes(ws.info.role)
