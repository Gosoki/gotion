/** 关系图的数据结构、排布和标签取舍。不碰界面，方便单独测试。 */
import { forceCollide, forceLink, forceManyBody, forceSimulation, forceX, forceY, type Simulation, type SimulationLinkDatum, type SimulationNodeDatum } from 'd3-force'

export interface GraphNode extends SimulationNodeDatum { id: string; title: string; icon: string | null; kind: 'page' | 'database'; db: string | null; row: boolean; n: number }
export interface GraphData { nodes: GraphNode[]; edges: [string, string][]; dbs: Record<string, { title: string; icon: string | null }>; more: boolean }
export type Edge = SimulationLinkDatum<GraphNode> & { source: GraphNode; target: GraphNode }

export const radius = (n: GraphNode) => 5 + Math.min(13, Math.sqrt(n.n) * 2.1)

/** 重新取数据后，还在的点留在原位，新来的点从它链接的点旁边长出来，画面不会整个跳一下。 */
export function carry(old: GraphNode[], next: GraphData): void {
  const at = new Map(old.map((n) => [n.id, n])), by = new Map(next.nodes.map((n) => [n.id, n]))
  for (const n of next.nodes) { const o = at.get(n.id); if (o) Object.assign(n, { x: o.x, y: o.y, fx: o.fx, fy: o.fy }) }
  for (const [s, t] of next.edges) for (const [a, b] of [[by.get(s)!, by.get(t)!], [by.get(t)!, by.get(s)!]] as const) if (a.x === undefined && b.x !== undefined) { a.x = b.x + 12; a.y = b.y! + 12 }
}

export function layout(d: GraphData): { sim: Simulation<GraphNode, Edge>; edges: Edge[] } {
  const by = new Map(d.nodes.map((n) => [n.id, n])), seen = new Set<string>(), edges: Edge[] = []
  for (const [s, t] of d.edges) { const k = s < t ? s + t : t + s; if (!seen.has(k)) { seen.add(k); edges.push({ source: by.get(s)!, target: by.get(t)! }) } }  // 互相链接只画一条线
  const sim = forceSimulation<GraphNode, Edge>(d.nodes).stop()
    .force('link', forceLink<GraphNode, Edge>(edges).distance((e) => 46 + radius(e.source) + radius(e.target)))
    .force('push', forceManyBody<GraphNode>().strength((n) => -90 - radius(n) * 14).distanceMax(700))
    .force('x', forceX<GraphNode>().strength(0.045)).force('y', forceY<GraphNode>().strength(0.06))
    .force('gap', forceCollide<GraphNode>((n) => radius(n) + 5))
  return { sim, edges }
}

export interface Box { x: number; y: number; w: number; h: number }
/** 从最要紧的开始放标签，和已经放下的重叠就不放。 */
export function placeLabels<T>(list: { item: T; box: Box; force?: boolean }[]): { item: T; box: Box }[] {
  const out: { item: T; box: Box }[] = [], grid = new Map<string, Box[]>(), S = 120
  for (const { item, box, force } of list) {
    const cells: string[] = []
    for (let i = Math.floor(box.x / S); i <= Math.floor((box.x + box.w) / S); i++) for (let j = Math.floor(box.y / S); j <= Math.floor((box.y + box.h) / S); j++) cells.push(`${i},${j}`)
    if (!force && cells.some((c) => grid.get(c)?.some((b) => b.x < box.x + box.w && box.x < b.x + b.w && b.y < box.y + box.h && box.y < b.y + b.h))) continue
    for (const c of cells) { if (!grid.has(c)) grid.set(c, []); grid.get(c)!.push(box) }
    out.push({ item, box })
  }
  return out
}
