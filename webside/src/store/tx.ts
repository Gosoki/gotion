/**
 * 乐观事务引擎。
 *
 * commit(ops)：立即改本地 → 排队提交 → 用服务端返回的权威记录校正；失败则按逆操作回滚。
 * 每次提交都会记录逆操作，因此移动、删除、改单元格、调视图……全部可以用同一个 ⌘Z 撤销。
 */
import { ref, shallowReactive } from 'vue'
import { ApiError, clientId, post } from '@/lib/api'
import { cacheDel, cacheKeys, cacheSet, cacheTake } from '@/lib/cache'
import { t } from '@/lib/i18n'
import type { Op, Option, Page, Prop, Role, View } from '@/types'
import { dbRows, dbs, dbState, dropPage, dropView, extraRoles, findView, isLocked, member, putPage, putProp, putView, rec, ws } from './records'
import { session } from './session'
import { toHome } from './sources'
import { toast, toastError } from './ui'

interface Entry { ops: Op[]; inverse: Op[]; ws: string; at: number; tries: number; done?: (ok: boolean) => void; settled?: Promise<boolean>; undoRef?: HistoryItem }
interface HistoryItem { redo: Op[]; undo: Op[]; label?: string }
/** 一个操作和它的逆操作 */
interface Step { op: Op; inv: Op[] }

const queue: Entry[] = []
let running = false
let sending = 0  // 队列最前面有几条正在请求中
let retryTimer: ReturnType<typeof setTimeout> | undefined
export const saving = ref(false)
export const stuck = ref(0)  // 因断网而排队的操作数

const undoStack = shallowReactive<HistoryItem[]>([])
const redoStack = shallowReactive<HistoryItem[]>([])
export const canUndo = () => undoStack.length > 0
export const canRedo = () => redoStack.length > 0

const omit = <T extends object>(o: T, ks: string[]) => Object.fromEntries(Object.entries(o).filter(([k]) => !ks.includes(k)))
/** 取出 patch 涉及的那些键的旧值；原来没有的记为 null（即删除）。 */
const oldOf = (cur: Record<string, any> | undefined, p: Record<string, any>) => Object.fromEntries(Object.keys(p).map((k) => [k, cur?.[k] ?? null]))
export function mergePatch<T extends Record<string, any>>(cur: T | undefined, p: Record<string, any>): T {
  const out: Record<string, any> = { ...cur }
  for (const [k, v] of Object.entries(p)) if (v === null || v === undefined) delete out[k]; else out[k] = v
  return out as T
}

// ── 逆操作 ───────────────────────────────────────────────
/** 改类型、删选项会丢掉一些值，完整的旧值由服务端返回后再补进对应的逆操作里。 */
const backs = new WeakMap<Op, Op>()
const backed = (op: Op, inv: Op) => { backs.set(op, inv); return [inv] }
function invert(op: Op): Op[] {
  const p = op.id ? rec.get(op.id) : undefined
  switch (op.op) {
    case 'page.create': return [{ op: 'page.trash', id: op.id }, ...giveBack(op.db_id, op.props ?? {}, op.id!)]
    case 'page.duplicate': return [{ op: 'page.trash', id: op.new_id }]
    case 'page.trash': return [{ op: 'page.restore', id: op.id }]
    case 'page.restore': return [{ op: 'page.trash', id: op.id }]
    case 'page.archive': return [{ op: 'page.archive', id: op.id, on: op.on === false }]
    case 'page.merge': return [{ op: 'page.unmerge', id: op.id, from: op.from }]
    case 'page.unmerge': return [{ op: 'page.merge', id: op.id, from: op.from }]
    case 'page.update': {
      if (!p) return []
      const set: Record<string, any> = {}
      for (const [k, v] of Object.entries(op.set)) set[k] = k === 'settings' ? oldOf(p.settings, v as object) : ((p as any)[k] ?? (k === 'title' ? '' : null))
      return [{ op: 'page.update', id: op.id, set }]
    }
    case 'page.props': return p ? [{ op: 'page.props', id: op.id, set: oldOf(p.props, op.set) }, ...giveBack(p.db_id, op.set, p.id)] : []
    case 'page.move': return p ? [
      { op: 'page.move', id: op.id, parent_id: p.parent_id, db_id: p.db_id, teamspace_id: p.teamspace_id, position: p.position },
      // 移到另一张表时，那边没有的列会丢值：移回来再写一遍
      ...(p.db_id && op.db_id && op.db_id !== p.db_id && Object.keys(p.props ?? {}).length ? [{ op: 'page.props', id: op.id, set: { ...p.props } } as Op] : []),
    ] : []
    case 'prop.create': return [{ op: 'prop.delete', database_id: op.database_id, id: op.id }]
    case 'prop.delete': return [{ op: 'prop.restore', database_id: op.database_id, id: op.id }]
    case 'prop.restore': return [{ op: 'prop.delete', database_id: op.database_id, id: op.id }]
    case 'prop.update': {
      const x = dbs.get(op.database_id)?.props.get(op.id!)
      if (!x) return []
      const set: Record<string, any> = {}
      for (const [k, v] of Object.entries(op.set)) set[k] = k === 'config' ? oldOf(x.config, v as object) : (x as any)[k] ?? null
      return [{ op: 'prop.update', database_id: op.database_id, id: op.id, set }]
    }
    case 'prop.convert': {
      const x = dbs.get(op.database_id)?.props.get(op.id!)
      return x ? backed(op, { op: 'prop.convert', database_id: op.database_id, id: op.id, type: x.type, config: x.config }) : []
    }
    case 'prop.options': {
      const d = dbs.get(op.database_id), x = d?.props.get(op.id!)
      if (!d || !x) return []
      const before = optionsOf(x), had = new Set(before.map((o) => o.id)), gone = new Set<string>(op.remove ?? []), changed = new Set<string>([...gone, ...(op.upsert ?? []).map((o: Option) => o.id)])
      const restore = gone.size ? Object.fromEntries(dbRows(d).map((r) => [r.id, r.props?.[x.id]]).filter(([, v]) => [v].flat().some((i) => gone.has(i)))) : undefined
      return backed(op, { op: 'prop.options', database_id: op.database_id, id: op.id, upsert: before.filter((o) => changed.has(o.id)), remove: [...changed].filter((i) => !had.has(i)), order: before.map((o) => o.id), restore })
    }
    case 'view.create': return [{ op: 'view.delete', id: op.id }]
    case 'view.delete': { const v = findView(op.id!); return v ? [{ op: 'view.create', ...v }] : [] }
    case 'view.update': {
      const v = findView(op.id!)
      if (!v) return []
      const set: Record<string, any> = {}
      for (const [k, x] of Object.entries(op.set)) set[k] = k === 'config' ? oldOf(v.config, x as object) : (v as any)[k]
      return [{ op: 'view.update', id: op.id, set }]
    }
    default: return []
  }
}

/** 对面那一列只能选一项时，关联过来等于从原主那里拿走：撤销要还回去。 */
function giveBack(dbId: string | undefined, set: Record<string, any>, me: string): Op[] {
  const d = dbId ? dbs.get(dbId) : undefined
  return Object.entries(set).flatMap(([k, v]) => {
    const x = d?.props.get(k), mid = x?.type === 'relation' ? (x.config.mirror_id as string | undefined) : undefined
    if (!mid || dbs.get(x!.config.database_id)?.props.get(mid)?.config.limit !== 1) return []
    return ((v ?? []) as string[]).flatMap((id): Op[] => { const cur = rec.get(id)?.props?.[mid] as string[] | undefined; return cur?.length && !cur.includes(me) ? [{ op: 'page.props', id, set: { [mid]: cur } }] : [] })
  })
}

// ── 本地应用 ─────────────────────────────────────────────
function applyLocal(op: Op) {
  const p = op.id ? rec.get(op.id) : undefined
  const now = Date.now(), me = session.user!.id
  const stamp = { updated_at: now, updated_by: me }
  switch (op.op) {
    case 'page.create': {
      if (p) return
      const page: Page = {
        id: op.id!, workspace_id: ws.info!.id, parent_id: op.db_id ?? op.parent_id ?? null, kind: op.kind ?? 'page', title: op.title ?? '', position: op.position ?? 'V', created_by: me, created_at: now, ...stamp,
        ...(op.db_id ? { db_id: op.db_id } : {}), ...(op.icon ? { icon: op.icon } : {}), ...(op.cover ? { cover: op.cover } : {}), ...(op.settings ? { settings: op.settings } : {}),
        ...(op.props ? { props: mergePatch({}, op.props) } : {}), ...(op.is_template ? { is_template: true } : {}),
        ...(!op.db_id && !op.parent_id ? (op.teamspace_id ? { teamspace_id: op.teamspace_id } : { owner_id: me }) : {}),
      }
      if (page.kind === 'database') {
        const d = dbState(page.id)
        d.state.status = 'ready'
        for (const x of op.properties ?? []) putProp({ config: {}, ...x, database_id: page.id })
        for (const v of op.views ?? []) putView({ config: {}, host_id: null, ...v, database_id: page.id })
      }
      putPage(page)
      if (op.db_id && op.props) for (const [k, v] of Object.entries(op.props)) mirror(page, k, [], v as string[])
      return
    }
    case 'page.update': {
      if (!p) return
      const set = { ...op.set }
      const next: any = { ...p, ...set, ...(Object.keys(set).length === 1 && 'position' in set ? {} : stamp) }
      if (set.settings) next.settings = mergePatch(p.settings, set.settings)
      for (const k of ['icon', 'cover']) if (!next[k]) delete next[k]
      if (next.is_template === false) delete next.is_template
      putPage(next)
      return
    }
    case 'page.props': {
      if (!p) return
      const set = Object.fromEntries(Object.entries(op.set).map(([k, v]) => [k, keepTrashed(p, k, v)]))
      putPage({ ...p, ...stamp, props: mergePatch(p.props, set) })
      for (const [k, v] of Object.entries(set)) mirror(p, k, p.props?.[k] ?? [], (v as string[]) ?? [])
      return
    }
    case 'page.move': {
      if (!p) return
      const { db_id: _d, teamspace_id: _t, owner_id: _o, ...rest } = p
      const parent = op.db_id ?? op.parent_id ?? null
      putPage({ ...rest, parent_id: parent, position: op.position ?? p.position, ...(op.db_id ? { db_id: op.db_id } : {}), ...(!parent ? (op.teamspace_id ? { teamspace_id: op.teamspace_id } : { owner_id: p.owner_id ?? me }) : {}) } as Page)
      return
    }
    case 'page.trash': if (p) putPage({ ...p, trashed_at: now, trashed_by: me }); return
    case 'page.restore': if (p) { const { trashed_at: _a, trashed_by: _b, ...r } = p; putPage(r as Page) } return
    // 合并成什么样由服务端算好送回来，本地先把并掉的收起来
    case 'page.merge': for (const i of op.from) { const r = rec.get(i); if (r) putPage({ ...r, trashed_at: now, trashed_by: me }) } return
    case 'page.unmerge': for (const i of op.from) { const r = rec.get(i); if (r) { const { trashed_at: _a, trashed_by: _b, ...x } = r; putPage(x as Page) } } return
    case 'page.archive': if (p) { const { archived_at: _, ...r } = p; putPage(op.on === false ? r : { ...r, archived_at: now }) } return
    case 'page.purge': dropPage(op.id!); return
    case 'prop.create': putProp({ config: {}, name: '', position: 'V', ...omit(op, ['op']) } as Prop); return
    case 'prop.update': {
      const x = dbs.get(op.database_id)?.props.get(op.id!)
      if (x) putProp({ ...x, ...omit(op.set, ['config']), config: op.set.config ? mergePatch(x.config, op.set.config) : x.config } as Prop)
      return
    }
    case 'prop.options': {
      const d = dbs.get(op.database_id), x = d?.props.get(op.id!)
      if (!d || !x) return
      const cur = new Map(optionsOf(x).map((o) => [o.id, o])), gone = new Set<string>(op.remove ?? []), rank = new Map<string, number>((op.order ?? []).map((i: string, n: number) => [i, n]))
      for (const o of op.upsert ?? []) cur.set(o.id, { ...cur.get(o.id), ...o })
      for (const i of gone) cur.delete(i)
      const at = (o: Option) => rank.get(o.id) ?? rank.size
      putProp({ ...x, config: { ...x.config, options: [...cur.values()].sort((a, b) => at(a) - at(b)) } })
      if (!gone.size && !op.restore) return
      for (const r of dbRows(d)) {
        const v = r.props?.[x.id], back = op.restore?.[r.id]
        let nv = Array.isArray(v) ? v.filter((i: string) => !gone.has(i)) : gone.has(v) ? undefined : v
        if (back) nv = Array.isArray(back) ? [...new Set([...back, ...(nv ?? [])])] : nv ?? back
        if (JSON.stringify(nv) !== JSON.stringify(v)) putPage({ ...r, props: mergePatch(r.props, { [x.id]: nv?.length ? nv : null }) })
      }
      return
    }
    case 'prop.convert': {  // 只有「变成文本」和撤销能在本地先算好，其余等服务端
      const d = dbs.get(op.database_id), x = d?.props.get(op.id!)
      if (!d || !x || !(op.values || op.type === 'text')) return
      for (const r of dbRows(d)) {
        const v = op.values ? op.values[r.id] : asText(r, x)
        if (v !== undefined || r.props?.[x.id] !== undefined) putPage({ ...r, props: mergePatch(r.props, { [x.id]: v || null }) })
      }
      putProp({ ...x, type: op.type, config: op.config ?? {} } as Prop)
      return
    }
    case 'prop.delete': case 'prop.restore': {
      const x = dbs.get(op.database_id)?.props.get(op.id!)
      if (!x) return
      const m = x.type === 'relation' && x.config.mirror_id ? dbs.get(x.config.database_id)?.props.get(x.config.mirror_id) : undefined
      for (const y of [x, m?.config.mirror_id === x.id ? m : undefined]) if (y) { const { deleted_at: _, ...r } = y; putProp(op.op === 'prop.delete' ? { ...r, deleted_at: now } : r) }
      return
    }
    case 'view.create': putView({ config: {}, host_id: null, name: '', position: 'V', ...omit(op, ['op']) } as View); return
    case 'view.update': {
      const v = findView(op.id!)
      if (v) putView({ ...v, ...omit(op.set, ['config']), config: op.set.config ? mergePatch(v.config, op.set.config) : v.config } as View)
      return
    }
    case 'view.delete': { const v = findView(op.id!); if (v) dropView(dbState(v.database_id), v.id); return }
  }
}
const optionsOf = (x: Prop): Option[] => x.config.options ?? []
function asText(r: Page, x: Prop): string {
  const v = r.props?.[x.id]
  if (v === undefined || v === null) return ''
  switch (x.type) {
    case 'relation': case 'page_ref': return (v as string[]).map((i) => `[[${i}]]`).join(', ')
    case 'select': case 'status': case 'multi_select': return [v].flat().map((i) => x.config.options?.find((o: Option) => o.id === i)?.name).filter(Boolean).join(', ')
    case 'date': return v.start + (v.end ? ` → ${v.end}` : '')
    case 'files': return (v as { name: string }[]).map((f) => f.name).join(', ')
    case 'person': return (v as string[]).map((i) => member(i)?.name).filter(Boolean).join(', ')
    default: return String(v)
  }
}
/** 链接着的条目在回收站里时，格子里看不见它：改这一格不该顺手把它丢掉，恢复以后链接还在。 */
function keepTrashed(p: Page, propId: string, v: any) {
  const old = p.props?.[propId], x = Array.isArray(old) && p.db_id ? dbs.get(p.db_id)?.props.get(propId) : undefined
  if (!x || !['relation', 'page_ref'].includes(x.type) || x.config.limit === 1) return v
  const hidden = (old as string[]).filter((i) => rec.get(i)?.trashed_at && !v?.includes(i))
  return hidden.length ? [...(v ?? []), ...hidden] : v
}
/** 双向关联：本地同步对面那一列，界面无需等服务端。 */
function mirror(p: Page, propId: string, before: string[], after: string[]) {
  const x = p.db_id ? dbs.get(p.db_id)?.props.get(propId) : undefined
  if (x?.type !== 'relation' || !x.config.mirror_id) return
  const mid = x.config.mirror_id as string, back = dbs.get(x.config.database_id)?.props.get(mid), single = back?.config.limit === 1
  if (back?.config.mirror_id !== propId) return
  for (const id of new Set([...before, ...after])) {
    const o = rec.get(id), has = after.includes(id)
    if (!o || has === before.includes(id)) continue
    let cur: string[] = o.props?.[mid] ?? []
    if (has && single && !cur.includes(p.id)) {  // 对面只能选一项：归到这边，就从原来那边移走
      for (const w of cur.map((i) => rec.get(i))) if (w) { const left = ((w.props?.[propId] ?? []) as string[]).filter((i) => i !== id); putPage({ ...w, props: mergePatch(w.props, { [propId]: left.length ? left : null }) }) }
      cur = []
    }
    putPage({ ...o, props: mergePatch(o.props, { [mid]: has ? [...new Set([...cur, p.id])] : cur.filter((i) => i !== p.id).length ? cur.filter((i) => i !== p.id) : null }) })
  }
}

// ── 提交 ─────────────────────────────────────────────────
export interface CommitOpts { undo?: boolean; label?: string }
/** 返回的 Promise 在服务端确认后兑现；界面不需要等它。 */
export function commit(ops: Op | Op[], o: CommitOpts = {}): Promise<boolean> {
  const list = Array.isArray(ops) ? ops : [ops]
  if (!list.length || !ws.info) return Promise.resolve(true)
  const names = new Set<string>(), left = { cols: new Set<string>(), options: new Set<string>() }, steps = list.flatMap((op) => toHome(op, left).flatMap((x) => allowed(x, names).map(perform)))
  if (left.cols.size) toast(t('有些条目所在的表没有「{name}」这一列，这一项没有写入', { name: [...left.cols].join('、') }), { kind: 'error' })
  if (left.options.size) toast(t('有些条目所在的表没有「{name}」这个选项，你也没有权限加上，这一项没有写入', { name: [...left.options].join('、') }), { kind: 'error' })
  if (names.size) toast(t('「{name}」只有能改结构的人能改，这一项没有写入', { name: [...names].join('、') }), { kind: 'error' })
  if (!steps.length) return Promise.resolve(false)
  if (group) { group.push(...steps); return Promise.resolve(true) }
  return record(steps, o)
}
/** 拖动换组、在分组里新建、粘贴……都可能碰到只读的列：在这里统一去掉，其余照常写入。 */
function allowed(op: Op, names: Set<string>): Op[] {
  const key = op.op === 'page.props' ? 'set' : op.op === 'page.create' ? 'props' : '', vals = key && op[key]
  const d = vals && dbs.get(op.db_id ?? rec.get(op.id!)?.db_id ?? ''), no = d ? Object.keys(vals).filter((k) => { const p = d.props.get(k); return p && isLocked(p) }) : []
  if (!no.length) return [op]
  for (const k of no) names.add(d!.props.get(k)!.name)
  const rest = Object.fromEntries(Object.entries(vals).filter(([k]) => !no.includes(k)))
  return op.op === 'page.props' && !Object.keys(rest).length ? [] : [{ ...op, [key]: rest }]
}
function perform(op: Op): Step { const inv = invert(op); applyLocal(op); return { op, inv } }
const reversed = (l: Step[]) => [...l].reverse().flatMap((s) => s.inv)
let group: Step[] | null = null
/** fn 里的多次 commit 合成一次提交、一步撤销。 */
export function together<T>(label: string, fn: () => T): T {
  if (group) return fn()
  const g: Step[] = (group = [])
  try { return fn() } finally { group = null; if (g.length) void record(slim(g), { label }) }
}
/** 内容太多、服务端没把旧值传回来：从撤销里拿掉，否则会显示「已撤销」、实际整列变空 */
function forget(op: Op, e?: Entry) {
  const i = e?.undoRef ? undoStack.indexOf(e.undoRef) : -1, j = queue.findIndex((x) => x.ops.includes(backs.get(op)!))
  if (j >= 0) { queue.splice(j, 1)[0]!.done?.(false); void import('./workspace').then((m) => m.loadDatabase(op.database_id, true)) }  // 已经点了撤销、还没发出去
  if (i >= 0) undoStack.splice(i, 1)
  if (i >= 0 || j >= 0) toast(t('这一列内容太多，这次改类型不能撤销'), { kind: 'error', ms: 8000 })
}
const refs = (o: unknown) => JSON.stringify(o)?.match(/[0-9a-f]{32}/g) ?? []
/** 新建的行紧接着填值：并进「新建」里一起提交。往后挪，等它用到的新列先建好；后面的操作牵涉到它时就挪到那之前为止。 */
function slim(steps: Step[]): Step[] {
  const made = new Map<string, Step>(), linked = new Set<string>(), rest: Step[] = []
  const flush = () => { rest.push(...made.values()); made.clear(); linked.clear() }
  for (const s of steps) {
    const { op } = s, m = op.id ? made.get(op.id) : undefined
    if (op.op === 'page.create' && op.db_id) { made.set(op.id!, { op: { ...op }, inv: [...s.inv] }); for (const i of refs(op.props)) linked.add(i) }
    else if (m && op.op === 'page.props') { m.op.props = mergePatch(m.op.props, op.set); m.inv.push(...s.inv.filter((o) => o.id !== op.id)); for (const i of refs(op.set)) linked.add(i) }
    else if (m && op.op === 'page.update' && Object.keys(op.set).join() === 'title') m.op.title = op.set.title
    else {
      if (made.size && (op.op.startsWith('page.') ? refs(op).some((i) => made.has(i) || linked.has(i)) : ['prop.delete', 'prop.convert'].includes(op.op) || (op.op === 'prop.options' && op.remove?.length))) flush()
      rest.push(s)
    }
  }
  flush()
  return rest
}
function record(steps: Step[], o: CommitOpts): Promise<boolean> {
  const list = steps.map((s) => s.op), inverse = reversed(steps)
  let item: HistoryItem | undefined
  if (o.undo !== false && inverse.length) {
    item = { redo: list, undo: inverse, label: o.label }
    const last = undoStack.at(-1)
    // 连续改同一处（例如输入标题）合并成一步
    if (last && mergeable(last, list)) last.redo = [...last.redo.slice(0, -1), foldOps(last.redo.at(-1)!, list[0]!)]
    else undoStack.push(item)
    if (undoStack.length > 200) undoStack.shift()
    redoStack.length = 0
    lastEdit = Date.now()
  }
  return enqueue(steps, item)
}
let lastEdit = 0
function mergeable(last: HistoryItem, ops: Op[]) {
  const a = last.redo.at(-1), b = ops[0]
  return ops.length === 1 && last.redo.length === 1 && a && b && a.op === 'page.update' && b.op === 'page.update' && a.id === b.id && Object.keys(a.set).join() === 'title' && Object.keys(b.set).join() === 'title' && Date.now() - lastEdit < 1500
}
const foldOps = (a: Op, b: Op): Op => ({ ...a, set: { ...a.set, ...b.set } })

const CHUNK = 4000  // 服务端一次最多收 5000 个操作
async function enqueue(steps: Step[], undoRef?: HistoryItem): Promise<boolean> {
  const all: Promise<boolean>[] = []
  for (let i = 0; i < steps.length; i += CHUNK) {
    const part = steps.slice(i, i + CHUNK)
    all.push(add({ ops: part.map((s) => s.op), inverse: reversed(part), ws: ws.info!.id, at: Date.now(), tries: 0, undoRef }))
  }
  saving.value = true
  persist()
  void pump()
  return (await Promise.all(all)).every(Boolean)
}
function add(e: Entry, index = queue.length): Promise<boolean> {
  e.settled = new Promise((done) => { e.done = done })
  queue.splice(index, 0, e)
  return e.settled
}
/** 本地刚建、服务端还没确认的页面。依赖它的请求（详情、正文、评论）等 settled 之后再发，否则会 404。 */
export function unsaved(id: string): { op: Op; settled: Promise<boolean> } | null {
  for (const e of queue) for (const op of e.ops) if ((op.op === 'page.create' && op.id === id) || (op.op === 'page.duplicate' && op.new_id === id)) return { op, settled: e.settled! }
  return null
}

// 队列按标签页分开存。都写在一处的话，两个标签页离线时会互相盖掉对方的改动
const keyOf = (tab: string) => `queue:${session.user?.id}:${tab}`
const persist = () => void (queue.length ? cacheSet(keyOf(clientId), queue.map((e) => ({ ops: e.ops, ws: e.ws, at: e.at }))) : cacheDel(keyOf(clientId)))

let backoff = 1000
/** 立即尝试提交（重新连上时调用） */
export function pump(): Promise<void> { return running ? Promise.resolve() : work() }
async function work() {
  running = true
  clearTimeout(retryTimer)
  let single = 0  // 大于 0 时逐条提交
  while (queue.length) {
    // 连续的小操作合并成一次请求，按工作区分批
    const batch: Entry[] = []
    let n = 0
    for (const e of queue) {
      // 改类型的撤销要等前一次改类型回来、拿到旧值才能发
      if (batch.length && e.ops.some((o) => o.op === 'prop.convert' && !o.values) && batch.some((b) => b.ops.some((o) => o.op === 'prop.convert'))) break
      if (e.ws !== queue[0]!.ws || (batch.length && (single > 0 || n + e.ops.length > 1000))) break
      batch.push(e)
      n += e.ops.length
    }
    sending = batch.length
    try {
      const res = await post('/tx', { workspace_id: batch[0]!.ws, ops: batch.flatMap((e) => e.ops) })
      queue.splice(0, batch.length)
      single = Math.max(0, single - 1)
      stuck.value = 0
      backoff = 1000
      const ops = batch.flatMap((e) => e.ops)
      for (const { index, final, ...old } of res.previous ?? []) {
        if (final) forget(ops[index]!, batch.find((e) => e.ops.includes(ops[index]!)))
        else Object.assign(backs.get(ops[index]!) ?? {}, old)
      }
      if (batch[0]!.ws === ws.info?.id) absorb(res)  // 途中切走了的话，别把那边的页面带进来
      for (const e of batch) e.done?.(true)
      persist()
    } catch (err) {
      if (batch.length > 1 && !waiting(err)) { single = batch.length; continue }  // 合并批里有一条失败：改为逐条提交，只回滚真正有问题的那条
      if (waiting(err) || (!(err instanceof ApiError && err.status < 500) && ++batch[0]!.tries < 6)) {
        stuck.value = queue.length
        running = false
        retryTimer = setTimeout(pump, backoff)
        backoff = Math.min(backoff * 2, 15_000)
        persist()
        return
      }
      queue.shift()
      single = Math.max(0, single - 1)
      fail(batch[0]!, err)
    } finally { sending = 0 }
  }
  running = false
  saving.value = false
  stuck.value = 0
  persist()
}
/** 断网、登录过期、被限流：操作本身没有问题，留在队列里等条件恢复，不能当成失败丢掉。 */
const waiting = (e: unknown) => e instanceof ApiError && (e.offline || e.status === 401 || e.status === 429)
function fail(e: Entry, err: unknown) {
  if (e.ws === ws.info?.id) for (const op of e.inverse) applyLocal(op)
  for (const op of e.ops) if (op.op === 'prop.convert') void import('./workspace').then((m) => m.loadDatabase(op.database_id, true))
  if (e.undoRef) { const i = undoStack.indexOf(e.undoRef); if (i >= 0) undoStack.splice(i, 1) }
  toastError(err)
  e.done?.(false)
}
export const unsent = () => queue.length
/** 退出登录前：最多等 ms 毫秒把队列提交完，返回是否已清空。 */
export async function drain(ms: number): Promise<boolean> {
  void pump()
  for (const end = Date.now() + ms; queue.length && Date.now() < end;) await new Promise((r) => setTimeout(r, 100))
  return !queue.length
}

/** 合入服务端记录；仍在排队的本地修改重新叠加在上面，输入不会被旧数据覆盖。 */
export function absorb(r: { pages?: Page[]; props?: Prop[]; views?: View[]; deleted_views?: string[]; purged?: string[]; reload?: string[]; roles?: Record<string, Role> }) {
  Object.assign(extraRoles, r.roles)
  const touched = new Set<string>()
  for (const p of r.pages ?? []) { putPage(p); touched.add(p.id) }
  for (const p of r.props ?? []) { putProp(p); touched.add(p.id) }
  for (const v of r.views ?? []) { putView(v); touched.add(v.id) }
  for (const id of r.deleted_views ?? []) { const v = findView(id); if (v) dropView(dbState(v.database_id), id) }
  for (const id of r.purged ?? []) if (!touched.has(id)) dropPage(id)
  if (queue.length) for (const e of queue) for (const op of e.ops) if (op.id && touched.has(op.id) && /update|props|move|trash|restore|archive/.test(op.op)) applyLocal(op)
  if (r.reload) void import('./workspace').then((m) => r.reload!.forEach((d) => m.loadDatabase(d, true)))
}

/** 整批加载之后调用：把还没提交成功的本地修改重新叠加上去。 */
export function reapply() { for (const e of queue) if (e.ws === ws.info?.id) e.ops.forEach(applyLocal) }

// ── 撤销 / 重做 ──────────────────────────────────────────
/** 撤掉「新建」之后继续往回撤，可能把它关联着的条目挪去别的表、解除关联：重做时照这个接回去。 */
function relations(id: string): Op[] {
  const p = rec.get(id), d = p?.db_id ? dbs.get(p.db_id) : undefined, set = Object.fromEntries(Object.entries(p?.props ?? {}).filter(([k]) => d?.props.get(k)?.type === 'relation'))
  return Object.keys(set).length ? [{ op: 'page.props', id, set }] : []
}
function replay(from: HistoryItem[], to: HistoryItem[], dir: 'undo' | 'redo') {
  const item = from.pop()
  if (!item) { toast(dir === 'undo' ? t('没有可以撤销的操作') : t('没有可以重做的操作')); return }
  const relink = dir === 'undo' ? item.undo.flatMap((o) => (o.op === 'page.trash' ? relations(o.id!) : [])) : []
  const steps = item[dir].map(perform), inverse = [...reversed(steps), ...relink]
  // 重做「新建」「复制」= 从回收站恢复，保留期间写的内容；重做「改类型」= 沿用上次生成的选项，后面几步才对得上；重做之后再撤销，回到重做那一刻的样子
  if (dir === 'redo') to.push({ ...item, undo: inverse.length ? inverse : item.undo })
  else to.push({ ...item, redo: item.redo.some((o) => ['page.create', 'page.duplicate', 'prop.convert'].includes(o.op)) ? inverse : item.redo })
  void enqueue(steps)
  toast((dir === 'undo' ? t('已撤销') : t('已重做')) + (item.label ? `：${item.label}` : ''), { ms: 1600 })
}
export const undo = () => replay(undoStack, redoStack, 'undo')
export const redo = () => replay(redoStack, undoStack, 'redo')
export function clearHistory() { undoStack.length = redoStack.length = 0 }

// 占住一把只属于本标签页的锁：关掉或崩溃时自动释放，别的标签页据此判断能不能接手它没提交完的操作
const lockOf = (tab: string) => `gotion-tab-${tab}`
const bus = typeof BroadcastChannel === 'undefined' ? null : new BroadcastChannel('gotion-tabs')
if (typeof navigator !== 'undefined' && navigator.locks) void navigator.locks.request(lockOf(clientId), () => new Promise(() => {}))
if (bus) bus.onmessage = (e) => { if (e.data?.ask === clientId) bus.postMessage({ alive: clientId }) }
async function alive(tab: string): Promise<boolean> {
  if (navigator.locks) return !!(await navigator.locks.query()).held?.some((l) => l.name === lockOf(tab))
  if (!bus) return false
  // 用 http 打开（局域网自托管）时没有 Web Locks，改为喊一声看有没有人应
  return new Promise((resolve) => {
    const hear = (e: MessageEvent) => { if (e.data?.alive === tab) end(true) }, timer = setTimeout(() => end(false), 300)
    const end = (v: boolean) => { clearTimeout(timer); bus.removeEventListener('message', hear); resolve(v) }
    bus.addEventListener('message', hear)
    bus.postMessage({ ask: tab })
  })
}
let resumed: { uid: string; run: Promise<void> } | null = null
/** 启动时接手上次断网、崩溃、登录过期留下的操作；排在这次打开后的新操作前面。重复调用等的是同一次。 */
export function resumeQueue(): Promise<void> {
  const uid = session.user?.id
  if (!uid) return Promise.resolve()
  if (resumed?.uid !== uid) resumed = { uid, run: resume(uid) }
  return resumed.run
}
async function resume(uid: string): Promise<void> {
  const saved: { ops: Op[]; ws: string; at: number }[] = []
  for (const k of await cacheKeys(`queue:${uid}:`)) if (k !== keyOf(clientId) && !(await alive(k.split(':')[2]!))) saved.push(...((await cacheTake<typeof saved>(k)) ?? []))
  if (!saved.length) return
  saved.sort((a, b) => a.at - b.at).forEach((e, i) => void add({ ...e, tries: 0, inverse: e.ws === ws.info?.id ? reversed(e.ops.map(perform)) : [] }, sending + i))
  reapply()
  persist()
  saving.value = true
}
if (typeof window !== 'undefined') {
  addEventListener('online', () => { if (queue.length) void pump() })
  addEventListener('beforeunload', (e) => { if (queue.length && !stuck.value) e.preventDefault() })
}
