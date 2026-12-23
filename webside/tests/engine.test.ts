/** 分组里拖动不改值、逐级汇总不少算、互相汇总不卡死、文字认成数字的边界。 */
import { describe, expect, it, vi } from 'vitest'

const mem = new Map<string, string>()
vi.mock('@/router', () => ({ router: { push: () => {}, currentRoute: { value: { params: {}, query: {} } } } }))
vi.stubGlobal('localStorage', { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v), removeItem: (k: string) => mem.delete(k) })
vi.mock('@/lib/api', () => ({ ApiError: class extends Error {}, clientId: 'c', post: () => new Promise(() => {}), get: () => new Promise(() => {}), put: () => new Promise(() => {}), patch: () => new Promise(() => {}), del: () => new Promise(() => {}) }))
vi.mock('@/lib/cache', () => ({ cacheDel: async () => {}, cacheKeys: async () => [], cacheSet: async () => {}, cacheTake: async () => null }))
vi.mock('@/store/ui', () => ({ toast: () => {}, toastError: () => {}, prefs: { weekStart: 1 }, isMobile: { value: false } }))
vi.mock('@/store/session', () => ({ session: { user: { id: 'me', name: '我' } } }))
const { commit } = await import('@/store/tx'), { rec, dbs, ws } = await import('@/store/records')
const { groupRows, valueOf } = await import('@/database/engine'), { fromClip, parseNumber, Pool } = await import('@/database/values')
const { placeRows } = await import('@/database/place'), { mapProps, parse } = await import('@/database/formula/lang')

let n = 0
const id = () => (++n).toString(16).padStart(32, '0'), run = (ops: any) => void commit(ops, { undo: false })
;(ws as any).info = { id: 'w', role: 'owner', name: 'w' }
function table(props: any[], rows: any[]) {
  const d = id(), ids = rows.map(id)
  run([{ op: 'page.create', id: d, kind: 'database', title: 'D', position: 'V', properties: [{ id: 'title', name: '名称', type: 'title', position: 'A' }, ...props.map((p, i) => ({ position: 'B' + i, config: {}, ...p }))], views: [] }])
  run(rows.map((props, i) => ({ op: 'page.create', id: ids[i], db_id: d, title: `r${i}`, position: 'V' + i, props })))
  return { d, ids, p: (k: string) => dbs.get(d)!.props.get(k)!, rows: () => ids.map((i) => rec.get(i)!) }
}

describe('分组里拖动', () => {
  const at = (d: number, h = 0) => new Date(2026, 11, d, h).toISOString()
  const a = table([{ id: 'd', name: '日', type: 'date' }, { id: 'n', name: '数', type: 'number' }, { id: 'm', name: '签', type: 'multi_select', config: { options: [{ id: 'A', name: 'A' }, { id: 'B', name: 'B' }] } }, { id: 's', name: '态', type: 'status', config: { options: [{ id: 's1', name: '进行中', group: 'doing' }, { id: 's2', name: '审核中', group: 'doing' }] } }], [
    { d: { start: '2026-12-03' }, n: 3, m: ['A'], s: 's1' },
    { d: { start: at(20, 14), end: at(22, 15), remind: '1h' }, n: 7, m: ['A', 'B'], s: 's2' },
    { d: { start: '2027-01-08' }, n: 12 },
  ])
  const drag = (prop: string, by: string | undefined, i: number, to: string, from?: string) => {
    const gs = groupRows(a.rows(), a.p(prop), { prop, by } as any), g = gs.find((x) => x.key === to)!
    placeRows({ id: a.d, config: { value: {} } } as any, [a.ids[i]!], { groups: [g], list: g.rows, from })
    return a.rows()[i]!.props![prop]
  }
  it('只在本组里挪位置，值不变', () => {
    const was = { ...a.rows()[1]!.props }
    expect(drag('d', 'month', 1, '2026-12', '2026-12')).toEqual(was.d)
    expect(drag('n', '10', 1, '0', '0')).toBe(7)
    expect(drag('s', 'group', 1, 'doing', 'doing')).toBe('s2')
    expect(drag('m', undefined, 1, 'A', 'A')).toEqual(['A', 'B'])
  })
  it('换组：多选只换那一个，日期留着时刻和时长', () => {
    expect(drag('m', undefined, 1, 'B', 'A')).toEqual(['B'])
    expect(drag('d', 'month', 1, '2027-01', '2026-12')).toEqual({ start: new Date(2027, 0, 8, 14).toISOString(), end: new Date(2027, 0, 10, 15).toISOString(), remind: '1h' })
    expect(drag('n', '10', 1, '10', '0')).toBe(10)
  })
})

describe('分组', () => {
  const a = table([{ id: 't', name: '文', type: 'text' }, { id: 'n', name: '数', type: 'number' }, { id: 'f', name: '式', type: 'formula', config: { expression: 'prop("n")' } }], [{ t: '   ', n: -10 }, { t: 'x', n: -5 }, { n: 1.5 }, { n: 1.25 }, { n: 0.3 }])
  it('只有空格的文字归到「没有」；公式算出的数字按大小排', () => {
    expect(groupRows(a.rows(), a.p('t'), { prop: 't', by: 'alpha' } as any).map((g) => g.key)).toEqual(['X', '~none'])
    expect(groupRows(a.rows(), a.p('f'), { prop: 'f' } as any).map((g) => g.key)).toEqual(['-10', '-5', '0.3', '1.25', '1.5'])
    expect(groupRows(a.rows().slice(4), a.p('n'), { prop: 'n', by: '0.1' } as any).map((g) => g.key)).toEqual(['0.3'])
  })
})

describe('逐级汇总', () => {
  it('四十层的合计一层不少；互相汇总马上有结果', () => {
    const N = 40, a = table([{ id: 'kids', name: '子项', type: 'relation' }, { id: 'own', name: '自身', type: 'number' }, { id: 'sum', name: '子计', type: 'rollup' }, { id: 'tot', name: '合计', type: 'formula', config: { expression: 'prop("own") + prop("sum")' } }], Array.from({ length: N }, () => ({ own: 1 })))
    run([{ op: 'prop.update', database_id: a.d, id: 'kids', set: { config: { database_id: a.d } } }, { op: 'prop.update', database_id: a.d, id: 'sum', set: { config: { relation_prop: 'kids', target_prop: 'tot', fn: 'sum' } } }])
    run(a.ids.slice(0, -1).map((x, i) => ({ op: 'page.props', id: x, set: { kids: [a.ids[i + 1]] } })))
    expect(a.rows().map((r) => valueOf(r, a.p('tot')))).toEqual(Array.from({ length: N }, (_, i) => N - i))
    // 每一条都连着全部：以前要算 8 的 12 次方遍
    const b = table([{ id: 'r', name: '关', type: 'relation' }, { id: 's', name: '计', type: 'rollup' }], Array.from({ length: 8 }, () => ({})))
    run([{ op: 'prop.update', database_id: b.d, id: 'r', set: { config: { database_id: b.d } } }, { op: 'prop.update', database_id: b.d, id: 's', set: { config: { relation_prop: 'r', target_prop: 's', fn: 'sum' } } }, ...b.ids.map((x) => ({ op: 'page.props', id: x, set: { r: b.ids } }))])
    const t0 = performance.now()
    b.rows().forEach((r) => valueOf(r, b.p('s')))
    expect(performance.now() - t0).toBeLessThan(500)
  })
  it('公式引用自己仍然报循环', () => {
    const a = table([{ id: 'x', name: 'x', type: 'formula', config: { expression: 'prop("y") + 1' } }, { id: 'y', name: 'y', type: 'formula', config: { expression: 'prop("x") + 1' } }], [{}])
    expect(() => valueOf(a.rows()[0]!, a.p('x'))).toThrow('cycle')
  })
})

describe('认数字和引号', () => {
  it('日期、电话、写歪的逗号不是数字', () => {
    for (const s of ['2026-12-24', '090-1234-5678', '1/2', '1,2', '123 4567', '约三百', '', '-']) expect(parseNumber(s), s).toBeNull()
    for (const [s, v] of [['1,234.5', 1234.5], ['¥1,200', 1200], ['50%', 0.5], ['７％', 0.07], ['-3', -3], ['=10-4/2', 8], ['12+5', 17], ['1 234 567', 1234567], ['.5', 0.5]] as const) expect(parseNumber(s), s).toBe(v)
  })
  it('字符串和列名里能写中文引号', () => {
    const names = mapProps('prop("abc1") + “好”', () => '我的“书”名')
    expect(names).toBe('prop("我的“书”名") + “好”')
    expect(mapProps(names, () => 'abc1')).toBe('prop("abc1") + “好”')
    expect(() => parse('if(prop("a") > 3, "“完成”", "")')).not.toThrow()
  })
})

describe('复制到另一列', () => {
  it('重名的链接接到原来那一条；名字带逗号的选项不拆开', () => {
    const a = table([], [{}, {}])
    run(a.ids.map((x) => ({ op: 'page.update', id: x, set: { title: '同名' } })))
    const b = table([{ id: 'r1', name: '关1', type: 'relation', config: { database_id: a.d } }, { id: 'r2', name: '关2', type: 'relation', config: { database_id: a.d } }, { id: 'l', name: '链接', type: 'page_ref' }, { id: 'm1', name: '城市', type: 'multi_select', config: { options: [{ id: 'x', name: 'Tokyo, Japan' }] } }, { id: 'm2', name: '城市2', type: 'multi_select', config: { options: [{ id: 'y', name: 'Tokyo, Japan' }] } }], [{}])
    const link = { t: '同名', type: 'relation', prop: 'r1', db: b.d, v: [a.ids[1]] }
    expect([fromClip(link, b.p('r2'), new Pool()), fromClip(link, b.p('l'), new Pool())]).toEqual([[a.ids[1]], [a.ids[1]]])
    expect(fromClip({ t: 'Tokyo, Japan', type: 'multi_select', prop: 'm1', db: b.d, v: ['x'] }, b.p('m2'), new Pool())).toEqual(['y'])
  })
})
