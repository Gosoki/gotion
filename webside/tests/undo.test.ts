/** 「所有操作都能撤销」：随机做一串，全部撤销要回到原样，全部重做要回到做完的样子。 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mem = new Map<string, string>()
vi.stubGlobal('localStorage', { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v), removeItem: (k: string) => mem.delete(k) })
vi.mock('@/lib/api', () => ({ ApiError: class extends Error {}, clientId: 'c', post: () => new Promise(() => {}), get: () => new Promise(() => {}), put: () => new Promise(() => {}), patch: () => new Promise(() => {}), del: () => new Promise(() => {}) }))
vi.mock('@/lib/cache', () => ({ cacheDel: async () => {}, cacheKeys: async () => [], cacheSet: async () => {}, cacheTake: async () => null }))
vi.mock('@/store/ui', () => ({ toast: () => {}, toastError: () => {} }))
vi.mock('@/store/session', () => ({ session: { user: { id: 'me', name: '我' } } }))

const { commit, undo, redo, canUndo, canRedo, together, clearHistory } = await import('@/store/tx')
const { rec, dbs, ws, extraRoles } = await import('@/store/records')
void extraRoles

function rng(seed: number) { return () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 2 ** 32 } }
const drop = new Set(['updated_at', 'updated_by', 'trashed_at', 'trashed_by', 'archived_at', 'created_at'])
/** 在回收站里的等于没有；时间戳不比 */
function shot() {
  const blank = (v: any) => v === undefined || v === null || (typeof v === 'object' && !Object.keys(v).length)
  const clean = (o: object): object => Object.fromEntries(Object.entries(o).map(([k, v]) => [k, ['props', 'settings', 'config'].includes(k) && v ? clean(v) : v] as const).filter(([k, v]) => !drop.has(k) && !blank(v)).sort(([a], [b]) => (a < b ? -1 : 1)))
  const live = [...rec.values()].filter((p) => !p.trashed_at), has = new Set(live.map((p) => p.id))
  // 关联到回收站里的条目：值还留着（恢复时用得上），界面不显示，这里也当没有；先后不算
  const seen = (props?: object) => Object.fromEntries(Object.entries(props ?? {}).map(([k, v]) => [k, (k === 'ra' || k === 'rb') && Array.isArray(v) ? v.filter((x) => has.has(x)).sort() : v]))
  return JSON.stringify({
    pages: live.map((p) => ({ ...clean({ ...p, props: seen(p.props) }), arch: !!p.archived_at })).sort((a: any, b: any) => (a.id < b.id ? -1 : 1)),
    dbs: [...dbs].filter(([id]) => has.has(id)).sort(([a], [b]) => (a < b ? -1 : 1)).map(([id, d]) => [id, [...d.props.values()].filter((x) => !x.deleted_at).map(clean).sort((a: any, b: any) => (a.id < b.id ? -1 : 1)), [...d.views.values()].map(clean).sort((a: any, b: any) => (a.id < b.id ? -1 : 1))]),
  })
}
/** 哪里不一样 */
function diff(a: string, b: string) {
  if (a === b) return ''
  const x = JSON.parse(a), y = JSON.parse(b), flat = (s: any) => new Map<string, string>([...s.pages.map((p: any) => [p.id, JSON.stringify(p)]), ...s.dbs.flatMap(([d, ps, vs]: any) => [...ps, ...vs].map((q: any) => [`${d.slice(-2)}/${q.id}`, JSON.stringify(q)]))])
  const fx = flat(x), fy = flat(y)
  return [...new Set([...fx.keys(), ...fy.keys()])].filter((k) => fx.get(k) !== fy.get(k)).map((k) => `\n  现在 ${fx.get(k)}\n  应为 ${fy.get(k)}`).join('')
}
let n = 0
const id = () => (++n).toString(16).padStart(32, '0')

function world(single = false) {
  rec.clear(); dbs.clear(); clearHistory()
  ;(ws as any).info = { id: 'w', role: 'owner', name: 'w' }
  const A = id(), B = id(), P = id()
  const db = (d: string, other: string, mine: string, mirror: string) => ({ op: 'page.create', id: d, kind: 'database', title: d.slice(-2), position: 'V', properties: [
    { id: 'title', name: '名称', type: 'title', position: 'A' }, { id: 'txt', name: '文字', type: 'text', position: 'B' }, { id: 'tag', name: '标签', type: 'multi_select', position: 'C', config: { options: [{ id: 'x', name: 'X' }, { id: 'y', name: 'Y' }, { id: 'z', name: 'Z' }] } },
    { id: 'one', name: '单选', type: 'select', position: 'D', config: { options: [{ id: 'p', name: 'P' }, { id: 'q', name: 'Q' }] } }, { id: mine, name: '关联', type: 'relation', position: 'E', config: { database_id: other, mirror_id: mirror, ...(single && mine === 'rb' ? { limit: 1 } : {}) } }], views: [{ id: id(), name: '表', type: 'table', position: 'V' }] })
  void commit([db(A, B, 'ra', 'rb'), db(B, A, 'rb', 'ra'), { op: 'page.create', id: P, title: '页', position: 'V' }] as any, { undo: false })
  for (const d of [A, B]) for (let i = 0; i < 4; i++) void commit({ op: 'page.create', id: id(), db_id: d, title: `${i}`, position: 'V' + i, props: { txt: `t${i}`, tag: ['x', 'y'].slice(0, i % 3), ...(i % 2 ? { one: 'p' } : {}) } } as any, { undo: false })
  return { A, B, P }
}

function step(r: () => number, w: ReturnType<typeof world>) {
  const of = <T>(l: T[]): T => l[Math.floor(r() * l.length)]!
  const d = of([w.A, w.B]), rel = d === w.A ? 'ra' : 'rb', other = d === w.A ? w.B : w.A
  const live = (x: string) => [...rec.values()].filter((p) => p.db_id === x && !p.trashed_at).map((p) => p.id), row = of(live(d)), D = dbs.get(d)!
  const props = [...D.props.values()], alive = props.filter((x) => !x.deleted_at), views = [...D.views.values()], has = (k: string) => !!D.props.get(k) && !D.props.get(k)!.deleted_at
  const make: (() => any)[] = [
    () => ({ op: 'page.create', id: id(), db_id: d, title: 'new', position: 'W', props: has(rel) ? { [rel]: [of(live(other))].filter(Boolean) } : { txt: 'n' } }),
    () => ({ op: 'page.create', id: id(), parent_id: w.P, title: 'sub', position: 'V' }),
    () => row && { op: 'page.update', id: row, set: { title: `T${Math.floor(r() * 9)}`, ...(r() < 0.3 ? { icon: of(['🍎', null]) } : {}) } },
    () => row && { op: 'page.update', id: row, set: { settings: { [of(['a', 'b'])]: of([1, 2, null]) } } },
    () => row && has('txt') && { op: 'page.props', id: row, set: { txt: of(['q', 'w', null]) } },
    () => row && has('tag') && { op: 'page.props', id: row, set: { tag: of([['x'], ['y', 'z'], null]) } },
    () => row && has(rel) && { op: 'page.props', id: row, set: { [rel]: of([null, [of(live(other))].filter(Boolean), live(other).slice(0, D.props.get(rel)!.config.limit ?? 2)]) } },
    () => row && live(d).length > 1 && { op: 'page.trash', id: row },
    () => row && { op: 'page.archive', id: row, on: !rec.get(row)!.archived_at },
    () => row && live(d).length > 1 && { op: 'page.move', id: row, parent_id: w.P, position: 'M' },
    () => row && { op: 'page.move', id: row, db_id: d, parent_id: d, position: of(['B', 'Q', 'Z']) },
    () => ({ op: 'prop.create', database_id: d, id: 'n' + ++n, name: '新列', type: 'number', position: 'F' }),
    () => { const x = of(alive.filter((y) => y.type !== 'title')); return x && { op: 'prop.delete', database_id: d, id: x.id } },
    () => { const x = of(alive); return { op: 'prop.update', database_id: d, id: x.id, set: of([{ name: 'N' + ++n }, { config: { wide: of([1, null]) } }, { position: of(['A1', 'C1', 'Z']) }]) } },
    () => { const x = of(['tag', 'one']), o = (D.props.get(x)?.config.options ?? []) as { id: string }[]; return has(x) && { op: 'prop.options', database_id: d, id: x, upsert: [{ id: 'o' + ++n, name: 'O' }], ...(o.length && r() < 0.6 ? { remove: [of(o).id] } : {}), ...(r() < 0.3 ? { order: o.map((y) => y.id).reverse() } : {}) } },
    () => ({ op: 'view.create', database_id: d, id: id(), name: '板', type: 'board', position: 'W', config: { group: { prop: 'one' } } }),
    () => { const v = of(views); return v && { op: 'view.update', id: v.id, set: of([{ name: 'V' + ++n }, { config: { widths: of([{ txt: 9 }, null]) } }, { type: 'list' }]) } },
    () => views.length > 1 && { op: 'view.delete', id: of(views).id },
  ]
  return of(make)()
}

describe('撤销', () => {
  beforeEach(() => { vi.useFakeTimers() })
  it('随机做 40 步再全部撤销、全部重做，来回都一致（60 组）', () => {
    for (let seed = 1; seed <= 60; seed++) {
      const r = rng(seed), w = world(seed % 2 === 0), log: string[] = [], states = [shot()]
      for (let i = 0; i < 40; i++) {
        vi.advanceTimersByTime(5000)  // 隔得久，标题改动不合并成一步
        const ops: any[] = []
        const act = () => { const op = step(r, w); if (op) { ops.push(op); void commit(op) } }
        if (r() < 0.3) together('一起', () => { for (let k = 0; k < 3; k++) act() }); else act()
        if (!ops.length) continue
        const now = shot()
        log.push(JSON.stringify(ops)); states.push(now)
      }
      const end = states.length - 1
      for (let i = end; i > 0; i--) { expect(canUndo()).toBe(true); undo(); expect(diff(shot(), states[i - 1]!), `种子 ${seed}：撤销第 ${i} 步 ${log[i - 1]}`).toBe('') }
      expect(canUndo()).toBe(false)
      for (let i = 1; i <= end; i++) { redo(); expect(diff(shot(), states[i]!), `种子 ${seed}：重做第 ${i} 步 ${log[i - 1]}`).toBe('') }
      expect(canRedo()).toBe(false)
    }
  }, 30_000)
})
