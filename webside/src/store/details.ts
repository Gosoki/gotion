/** 页面详情：权限、发布状态、订阅、反链数……打开页面时拉取，离线时用本地已有信息。 */
import { reactive } from 'vue'
import { ApiError, get } from '@/lib/api'
import { router } from '@/router'
import type { Role } from '@/types'
import { debounce } from '@/lib/util'
import { addPeople, bulk, putPage, putProp, putView, rec, dbState, ws } from './records'
import { onMessage } from './socket'
import { reapply, unsaved } from './tx'
import { extraRoles, loadDatabase, openWorkspace, recordVisit, roleOf } from './workspace'

export interface Detail {
  status: 'loading' | 'ready' | 'missing'; role?: Role; trashed: boolean; subscription: 'all' | 'mentions' | 'off'; backlinks: number; openComments: number
  publish?: { slug: string; indexable: boolean; allow_duplicate: boolean; expires_at?: number | null }; ancestors: { id: string; title: string; icon?: string; kind: string }[]
}
const map = reactive(new Map<string, Detail>())
export const detailOf = (id: string) => map.get(id)

export async function loadDetail(id: string, visit = true): Promise<void> {
  if (!map.has(id)) map.set(id, { status: rec.has(id) ? 'ready' : 'loading', trashed: false, subscription: 'all', backlinks: 0, openComments: 0, ancestors: [] })
  await unsaved(id)?.settled
  try {
    const at = performance.now(), d = await get(`/pages/${id}`)
    if (d.member && d.page.workspace_id !== ws.info?.id) {
      if (!shown(id)) return  // 已经离开这一页（例如正在切到别的工作区），不要再切回去
      await openWorkspace(d.page.workspace_id)
    }
    // 靠公开链接进来、只能看的外人用公开页看：实时协作不对他们开放
    if (visit && !d.member && d.role === 'view' && shown(id)) { void router.replace('/v/' + id); return }
    addPeople(d.people)
    bulk(at, () => putPage(d.page))
    reapply()
    if (d.database && d.page.db_id) {
      if (d.database.page && !rec.has(d.database.page.id)) putPage(d.database.page)
      const st = dbState(d.page.db_id)
      const had = roleOf(d.page.db_id)
      if (d.database.role) extraRoles[d.page.db_id] = d.database.role
      if (st.state.status === 'ready' && had !== roleOf(d.page.db_id)) void loadDatabase(d.page.db_id, true).catch(() => {})  // 能看到的列可能不同
      if (st.state.status === 'idle') { d.database.props.forEach(putProp); d.database.views.forEach(putView) }
    }
    if (extraRoles[id] && extraRoles[id] !== d.role && d.page.kind === 'database') void loadDatabase(id, true).catch(() => {})  // 能看到的列可能不同
    extraRoles[id] = d.role
    map.set(id, { status: 'ready', role: d.role, trashed: d.trashed, subscription: d.subscription ?? 'all', backlinks: d.backlinks ?? 0, openComments: d.open_comments ?? 0, publish: d.publish, ancestors: d.ancestors })
    if (visit && !d.trashed && d.member) recordVisit(id)
  } catch (e) {
    const x = e as ApiError
    if (x.offline && rec.has(id)) { map.get(id)!.status = 'ready'; return }
    map.get(id)!.status = 'missing'
  }
}
const shown = (id: string) => typeof location !== 'undefined' && location.href.includes(id)
/** 权限有变：正打开着的页面立刻重取，其余的等下次打开 */
const recheck = debounce(() => {
  for (const id of Object.keys(extraRoles)) if (!shown(id)) delete extraRoles[id]
  for (const id of map.keys()) if (shown(id)) void loadDetail(id, false)
}, 300)
onMessage((m) => { if (m.type === 'perms' || m.type === 'members') recheck() })
export const patchDetail = (id: string, p: Partial<Detail>) => { const d = map.get(id); if (d) Object.assign(d, p) }
