/** 合并别的表：读的时候翻译成本表的列，写的时候落到条目自己那张表。 */
import { beforeEach, describe, expect, it, vi } from 'vitest'

const mem = new Map<string, string>(), said: string[] = []
vi.stubGlobal('localStorage', { getItem: (k: string) => mem.get(k) ?? null, setItem: (k: string, v: string) => mem.set(k, v), removeItem: (k: string) => mem.delete(k) })
vi.mock('@/lib/api', () => ({ ApiError: class extends Error {}, clientId: 'c', post: () => new Promise(() => {}), get: () => new Promise(() => {}), put: () => new Promise(() => {}), patch: () => new Promise(() => {}), del: () => new Promise(() => {}) }))
vi.mock('@/lib/cache', () => ({ cacheDel: async () => {}, cacheKeys: async () => [], cacheSet: async () => {}, cacheTake: async () => null }))
vi.mock('@/store/ui', () => ({ toast: (s: string) => { said.push(s) }, toastError: () => {} }))
vi.mock('@/store/session', () => ({ session: { user: { id: 'me', name: '我' } } }))

const { commit, undo, clearHistory } = await import('@/store/tx')
const { rec, dbs, ws } = await import('@/store/records')
const { arrange, asRow, extraCols, lacks, mergedProps, rowsOf, savedSources, sourcesOf, spots } = await import('@/store/sources')

const W = 'a'.repeat(32), L = 'b'.repeat(32), C = 'c'.repeat(32), r1 = '1'.repeat(32), r2 = '2'.repeat(32), own = '3'.repeat(32)
const opt = (id: string, name: string) => ({ id, name, color: 'blue' })
const col = (id: string, name: string, type: string, position: string, config = {}) => ({ id, name, type, position, config })
const run = (ops: any) => commit(ops)
const db = (id: string, properties: any[], settings = {}) => ({ op: 'page.create', id, kind: 'database', title: id[0], position: 'V', settings, properties: [col('title', '名称', 'title', 'A'), ...properties], views: [{ id: 'v' + id[0], name: '表', type: 'table', position: 'V' }] })
const get = (id: string) => rowsOf(dbs.get(C)!).find((r) => r.id === id)!

beforeEach(() => {
  rec.clear(); dbs.clear(); clearHistory(); said.length = 0
  ;(ws as any).info = { id: 'w', role: 'owner', name: 'w' }
  run([
    db(W, [col('w1', '标签', 'multi_select', 'B', { options: [opt('w-a', '急'), opt('w-b', '会议')] }), col('w2', ' 截止 ', 'date', 'C'), col('w3', '花费', 'number', 'D')]),
    db(L, [col('l1', '标签', 'multi_select', 'B', { options: [opt('l-a', '急')] }), col('l2', '到期', 'date', 'C')]),
    db(C, [col('c1', '标签', 'multi_select', 'B', { options: [opt('c-a', '急')] }), col('c2', '截止', 'date', 'C'), col('c3', '备注', 'text', 'D')], { sources: [{ db: W }, { db: L, map: { c2: 'l2' } }] }),
    { op: 'page.create', id: r1, db_id: W, title: '开会', position: 'V', props: { w1: ['w-a', 'w-b'], w2: { start: '2026-05-01' }, w3: 5 } },
    { op: 'page.create', id: r2, db_id: L, title: '还书', position: 'A', props: { l1: ['l-a'], l2: { start: '2026-05-02' } } },
    { op: 'page.create', id: own, db_id: C, title: '自己的', position: 'V' },
  ])
})

describe('合并别的表', () => {
  it('列按名字和手动指定对上，同名选项算同一个，独有的选项补进来', () => {
    expect(rowsOf(dbs.get(C)!).map((r) => r.title)).toEqual(['自己的', '开会', '还书'])
    expect(get(r1).props).toEqual({ c1: ['c-a', 'w-b'], c2: { start: '2026-05-01' } })
    expect(get(r2).props).toEqual({ c1: ['c-a'], c2: { start: '2026-05-02' } })
    expect(mergedProps(dbs.get(C)!).get('c1')!.config.options.map((o: any) => o.name)).toEqual(['急', '会议'])
    expect(extraCols(C, W).map((p) => p.name)).toEqual(['花费'])
    expect([lacks(get(r1), dbs.get(C)!.props.get('c3')!), lacks(get(own), dbs.get(C)!.props.get('c3')!)]).toEqual([true, false])
  })
  it('手动排序时自己的在前，再按表的先后', () => {
    expect([own, r1, r2].map((i) => get(i).position)).toEqual([...[r2, own, r1].map((i) => get(i).position)].sort())
  })
  it('手动排序：合并进来的和自己的可以混着放，原来的表不动，一次撤销退回', () => {
    const order = () => rowsOf(dbs.get(C)!).sort((a, b) => (a.position < b.position ? -1 : 1)).map((r) => r.id), pos = (i: string) => get(i).position
    const put = (id: string, lo: string | null, hi: string | null) => run(arrange(C, [[id, spots(1, lo && pos(lo), hi && pos(hi))[0]!]], true))
    put(r2, null, own)
    expect(order()).toEqual([r2, own, r1])
    expect(rec.get(r2)!.position).toBe('A')
    put(own, r1, null)
    expect(order()).toEqual([r2, r1, own])
    expect(rec.get(own)!.position).toBe('V')
    put(r1, r2, own)
    put(own, r2, r1)
    expect(order()).toEqual([r2, own, r1])
    undo()
    expect(order()).toEqual([r2, r1, own])
    put(own, null, r2)
    expect(order()).toEqual([own, r2, r1])
    expect(Object.keys(rec.get(C)!.settings!).filter((k) => k === `at:${own}`)).toEqual([])  // 回到自己条目的位置，就不用再记在合集上
    expect(arrange(C, [[r1, 'V']], false)).toEqual([])  // 改不了合集设置的人，动不了合并进来的
  })
  it('列 id 一样也不会写错地方：按从哪张合集改的来对应', () => {
    const X = 'd'.repeat(32), late = { start: '2030-12-31' }
    run([{ op: 'prop.create', database_id: W, id: 'w9', name: '实际', type: 'date', config: {}, position: 'Z' }, { op: 'page.props', id: r1, set: { w9: { start: '2026-01-01' } } }])
    // X 的列 id 和来源表的另一列、和另一张合集都相同，但手动对应到「实际」
    run(db(X, [col('w2', '截止', 'date', 'C'), col('c2', '到期', 'date', 'D'), col('w3', '花费', 'number', 'E')], { sources: [{ db: W, map: { w2: 'w9', c2: '', w3: '' } }] }))
    run({ op: 'page.props', id: r1, via: X, set: { w2: late } })
    expect(rec.get(r1)!.props).toMatchObject({ w2: { start: '2026-05-01' }, w9: late })
    said.length = 0
    run({ op: 'page.props', id: r1, via: X, set: { c2: late, w3: 99 } })  // 设成没有对应的列：不写，说一声
    expect(rec.get(r1)!.props).toMatchObject({ w2: { start: '2026-05-01' }, w3: 5, w9: late })
    expect(said[0]).toContain('到期、花费')
    run({ op: 'page.props', id: r1, via: C, set: { c2: { start: '2026-07-07' } } })
    expect(rec.get(r1)!.props).toMatchObject({ w2: { start: '2026-07-07' }, w9: late })
    undo()
    expect(rec.get(r1)!.props).toMatchObject({ w2: { start: '2026-05-01' }, w9: late })
  })
  it('两张来源表里同名的选项算同一个，写回去各归各的', () => {
    run([{ op: 'prop.options', database_id: L, id: 'l1', upsert: [opt('l-b', '会议')] }, { op: 'page.props', id: r2, set: { l1: ['l-b'] } }])
    expect(get(r2).props!.c1).toEqual(['w-b'])
    expect(mergedProps(dbs.get(C)!).get('c1')!.config.options.map((o: any) => o.id)).toEqual(['c-a', 'w-b'])
    run({ op: 'page.props', id: r2, via: C, set: { c1: ['w-b', 'c-a'] } })
    expect(rec.get(r2)!.props!.l1).toEqual(['l-b', 'l-a'])
  })
  it('没有权限加选项：只跳过这一项，其余照写', () => {
    ;(ws as any).roles = { [L]: 'content' }
    run([{ op: 'page.props', id: r2, via: C, set: { c1: ['c-a', 'w-b'], c2: { start: '2026-08-08' } } }, { op: 'page.props', id: r1, via: C, set: { c1: ['w-b'] } }])
    expect(rec.get(r2)!.props).toEqual({ l1: ['l-a'], l2: { start: '2026-08-08' } })
    expect(rec.get(r1)!.props!.w1).toEqual(['w-b'])
    expect(dbs.get(L)!.props.get('l1')!.config.options).toHaveLength(1)
    expect(said.at(-1)).toContain('会议')
    ;(ws as any).roles = {}
  })
  it('自己的条目选了来源表才有的选项：一起补进自己的列', () => {
    const n = '6'.repeat(32)
    run({ op: 'page.create', id: n, db_id: C, title: '新的', position: 'W', props: { c1: ['w-b'] } })
    expect(dbs.get(C)!.props.get('c1')!.config.options.map((o: any) => o.id)).toEqual(['c-a', 'w-b'])
    expect(rec.get(n)!.props).toEqual({ c1: ['w-b'] })
  })
  it('来源表在回收站时不合并，但设置里还留着', () => {
    run({ op: 'page.trash', id: L })
    expect(sourcesOf(C).map((s) => s.db)).toEqual([W])
    expect(savedSources(C).map((s) => s.db)).toEqual([W, L])
  })
  it('表格最右边的空列不算「那张表没有的列」', () => {
    expect(lacks(get(r1), { id: '+', database_id: C, name: '', type: 'text', config: {}, position: '' } as any)).toBe(false)
  })
  it('同一条记录只翻译一次，改了才重来', () => {
    const a = asRow(rec.get(r1)!, C)
    expect(asRow(rec.get(r1)!, C)).toBe(a)
    run({ op: 'page.update', id: r1, set: { title: '改名' } })
    expect(get(r1).title).toBe('改名')
  })
  it('写回去：落到原来那张表的列，选项按名字对，没有就补一个', () => {
    run({ op: 'page.props', id: r2, set: { c1: ['c-a', 'w-b'], c2: { start: '2026-06-01' } } })
    expect(rec.get(r2)!.props).toEqual({ l1: ['l-a', 'w-b'], l2: { start: '2026-06-01' } })
    expect(dbs.get(L)!.props.get('l1')!.config.options.map((o: any) => o.name)).toEqual(['急', '会议'])
    expect(get(r2).props!.c1).toEqual(['c-a', 'w-b'])
    undo()
    expect(rec.get(r2)!.props).toEqual({ l1: ['l-a'], l2: { start: '2026-05-02' } })
    expect(dbs.get(L)!.props.get('l1')!.config.options).toHaveLength(1)
  })
  it('自己的条目选了别的表才有的选项：这张表也补上', () => {
    run({ op: 'page.props', id: own, set: { c1: ['w-b'] } })
    expect(dbs.get(C)!.props.get('c1')!.config.options.map((o: any) => o.name)).toEqual(['急', '会议'])
  })
  it('那边没有的列写不进去，别的照写，并且说一声', () => {
    run({ op: 'page.props', id: r1, set: { c3: '写点什么', c2: { start: '2026-07-01' } } })
    expect(rec.get(r1)!.props).toEqual({ w1: ['w-a', 'w-b'], w2: { start: '2026-07-01' }, w3: 5 })
    expect(said).toHaveLength(1)
  })
  it('直接建在别的表里', () => {
    const n = '4'.repeat(32)
    run({ op: 'page.create', id: n, db_id: L, via: C, title: '新的', position: 'Z', props: { c1: ['c-a'], c2: { start: '2026-08-01' } } })
    expect(rec.get(n)).toMatchObject({ db_id: L, props: { l1: ['l-a'], l2: { start: '2026-08-01' } } })
    expect(get(n).props).toEqual({ c1: ['c-a'], c2: { start: '2026-08-01' } })
  })
  it('去掉或删掉那张表，条目就不再出现', () => {
    run({ op: 'page.trash', id: L })
    expect(rowsOf(dbs.get(C)!).map((r) => r.title)).toEqual(['自己的', '开会'])
    run({ op: 'page.update', id: C, set: { settings: { sources: null } } })
    expect(rowsOf(dbs.get(C)!).map((r) => r.title)).toEqual(['自己的'])
  })
})
