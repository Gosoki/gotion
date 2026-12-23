import { describe, expect, it } from 'vitest'
import { carry, layout, placeLabels, radius, type GraphData, type GraphNode } from '@/views/graphLayout'

const node = (id: string, n = 1): GraphNode => ({ id, title: id, icon: null, kind: 'page', db: null, row: false, n })
const data = (n: number, edges: [string, string][]): GraphData => ({ nodes: Array.from({ length: n }, (_, i) => node(`n${i}`)), edges, dbs: {}, more: false })

describe('关系图', () => {
  it('互相链接只画一条线，点不重叠', () => {
    const d = data(40, [['n0', 'n1'], ['n1', 'n0'], ...Array.from({ length: 38 }, (_, i): [string, string] => ['n0', `n${i + 2}`])])
    const { sim, edges } = layout(d)
    expect(edges.length).toBe(39)
    sim.tick(300)
    for (const a of d.nodes) for (const b of d.nodes) if (a !== b) expect(Math.hypot(a.x! - b.x!, a.y! - b.y!)).toBeGreaterThan(radius(a) + radius(b))
  })
  it('重新取数据后原来的点不动，新点从它链接的点旁边出来', () => {
    const old = data(2, [['n0', 'n1']]); Object.assign(old.nodes[0]!, { x: 500, y: 300 }); Object.assign(old.nodes[1]!, { x: 10, y: 20 })
    const next = data(3, [['n0', 'n1'], ['n2', 'n0']])
    carry(old.nodes, next)
    expect(next.nodes.map((n) => [n.x, n.y])).toEqual([[500, 300], [10, 20], [512, 312]])
  })
  it('标签重叠时只留要紧的，选中的总要显示', () => {
    const box = (x: number) => ({ x, y: 0, w: 50, h: 16 })
    expect(placeLabels([{ item: 'a', box: box(0) }, { item: 'b', box: box(30) }, { item: 'c', box: box(60) }, { item: 'd', box: box(10), force: true }]).map((l) => l.item)).toEqual(['a', 'c', 'd'])
  })
})
