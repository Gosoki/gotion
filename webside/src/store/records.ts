/** 本地记录仓库：页面、数据库结构与行。组件只读这里，所有修改都走 tx.commit()。 */
import { computed, reactive, shallowReactive } from 'vue'
import { byPosition } from '@/lib/ids'
import type { CustomEmoji } from './emojis'
import type { Group, Member, Page, Prop, Role, Teamspace, View, WsInfo } from '@/types'

export const rec = shallowReactive(new Map<string, Page>())
export const treeIds = shallowReactive(new Set<string>())

export interface DbState {
  id: string
  props: Map<string, Prop>
  views: Map<string, View>
  rows: Set<string>
  state: { status: 'idle' | 'loading' | 'ready' | 'error'; loadedAt: number; partial: boolean }
}
export const dbs = shallowReactive(new Map<string, DbState>())
export function dbState(id: string): DbState {
  let d = dbs.get(id)
  if (!d) {
    d = { id, props: shallowReactive(new Map()), views: shallowReactive(new Map()), rows: shallowReactive(new Set()), state: reactive({ status: 'idle', loadedAt: 0, partial: false }) }
    dbs.set(id, d)
  }
  return d
}

export const ws = reactive({
  info: null as WsInfo | null,
  members: [] as Member[],
  emojis: [] as CustomEmoji[],
  groups: [] as Group[],
  teamspaces: [] as Teamspace[],
  favorites: [] as { page_id: string; position: string }[],
  recents: [] as { page_id: string; visited_at: number }[],
  sharedRows: [] as string[],
  roles: {} as Record<string, Role>,
  unread: 0,
  loaded: false,
})

/**
 * 每条记录最近一次被本地操作或实时事件改动的时刻。
 * 整批加载（启动快照、重连后重取）从发出请求到收到结果有一段时间，这期间改过的记录以本地为准，不能被旧快照盖掉。
 */
const changed = new Map<string, number>()
let since: number | null = null
export function bulk(requestedAt: number, fn: () => void) { since = requestedAt; try { fn() } finally { since = null } }
function mark(key: string): boolean {
  if (since !== null) return (changed.get(key) ?? -1) <= since
  changed.set(key, performance.now())
  return true
}

export function putPage(p: Page) {
  const old = rec.get(p.id)
  if (since === 0) p = { ...p, rev: 0 }  // 本机缓存只用来先出画面，不参与比较
  else if (old?.rev && p.rev && p.rev < old.rev) return  // 多个服务进程各自推送，偶尔后发先至：丢弃迟到的旧版本
  if (!mark(p.id)) return
  rec.set(p.id, Object.freeze(p))
  if (old?.db_id && old.db_id !== p.db_id) dbs.get(old.db_id)?.rows.delete(p.id)
  if (p.db_id) {
    treeIds.delete(p.id)
    const d = dbs.get(p.db_id)
    if (d) { if (p.trashed_at) d.rows.delete(p.id); else if (d.state.status !== 'idle' || d.rows.has(p.id)) d.rows.add(p.id) }
  } else treeIds.add(p.id)
}
export function dropPage(id: string) {
  if (!mark(id)) return
  const p = rec.get(id)
  rec.delete(id)
  treeIds.delete(id)
  if (p?.db_id) dbs.get(p.db_id)?.rows.delete(id)
}
export const putProp = (p: Prop) => { if (mark(`${p.database_id}/${p.id}`)) dbState(p.database_id).props.set(p.id, Object.freeze(p)) }
export const putView = (v: View) => { if (mark(v.id)) dbState(v.database_id).views.set(v.id, Object.freeze(v)) }
export const dropProp = (d: DbState, id: string) => { if (mark(`${d.id}/${id}`)) d.props.delete(id) }
export const dropView = (d: DbState, id: string) => { if (mark(id)) d.views.delete(id) }
export function findView(id: string): View | undefined { for (const d of dbs.values()) { const v = d.views.get(id); if (v) return v } }

/** 与页面树、数据库的权限不一样的页面和行，由服务端给出。 */
export const extraRoles = reactive<Record<string, Role>>({})

/** 这一列只有能改结构的人改得了，而我不是。服务端同样会拒绝；看不见的列根本不会发过来。 */
export const isLocked = (p: Prop) => !!p.config.restrict && !canReshape(p.database_id)
/** 能不能改这张表的结构（加列、加选项） */
export const canReshape = (db: string) => ['edit', 'full'].includes(extraRoles[db] ?? ws.roles[db] ?? 'full')

/** 自己或上级已归档：不出现在侧边栏、搜索、选择器和表格里，链接照常能打开。 */
export function isArchived(p: Page): boolean {
  let cur: Page | undefined = p
  for (let i = 0; cur && i < 100; i++) { if (cur.archived_at) return true; cur = cur.parent_id ? rec.get(cur.parent_id) : undefined }
  return false
}
/** 各种「选一个页面」的列表里该不该出现 */
export const listed = (p: Page) => !p.trashed_at && !p.is_template && !isArchived(p)

/** 父 id → 子页面（不含数据库行、归档与回收站）。根页面的键：'ts:<团队空间>'、'me'（我的私人区）。 */
export const childrenOf = computed(() => {
  const m = new Map<string, Page[]>()
  for (const id of treeIds) {
    const p = rec.get(id)
    if (!p || p.trashed_at || p.archived_at || p.is_template) continue
    const k = p.parent_id ?? (p.teamspace_id ? `ts:${p.teamspace_id}` : 'me')
    const a = m.get(k)
    if (a) a.push(p)
    else m.set(k, [p])
  }
  for (const a of m.values()) a.sort(byPosition)
  return m
})
export const kids = (key: string): Page[] => childrenOf.value.get(key) ?? []

export const memberMap = computed(() => new Map(ws.members.map((m) => [m.id, m])))
/** 访客不是工作区成员，拿不到成员名单；服务端只给页面里出现的那几个人的名字和头像 */
export function addPeople(l?: { id: string; name: string; avatar?: string | null }[]) { for (const u of l ?? []) if (!memberMap.value.has(u.id)) ws.members.push({ email: '', role: 'guest', joined_at: 0, ...u } as Member) }
export const member = (id?: string | null) => (id ? memberMap.value.get(id) : undefined)

export const liveProps = (d: DbState): Prop[] => [...d.props.values()].filter((p) => !p.deleted_at).sort(byPosition)
export const titleProp = (d: DbState): Prop | undefined => [...d.props.values()].find((p) => p.type === 'title')
export const dbViews = (d: DbState, host: string | null = null): View[] => [...d.views.values()].filter((v) => (v.host_id ?? null) === host).sort(byPosition)
export const dbRows = (d: DbState): Page[] => { const out: Page[] = []; for (const id of d.rows) { const p = rec.get(id); if (p && !p.trashed_at) out.push(p) } return out }

export function ancestors(id: string): Page[] {
  const out: Page[] = [], seen = new Set([id])
  let cur = rec.get(id)?.parent_id
  while (cur && !seen.has(cur)) {
    seen.add(cur)
    const p = rec.get(cur)
    if (!p) break
    out.unshift(p)
    cur = p.parent_id
  }
  return out
}
export const isInside = (id: string, root: string) => id === root || ancestors(id).some((a) => a.id === root)
export const isFavorite = (id: string) => ws.favorites.some((f) => f.page_id === id)
export function resetRecords() {
  rec.clear(); treeIds.clear(); dbs.clear(); changed.clear()
  Object.assign(ws, { info: null, members: [], emojis: [], groups: [], teamspaces: [], favorites: [], recents: [], sharedRows: [], roles: {}, unread: 0, loaded: false })
}
