import { computed, ref, watch } from 'vue'
import type { Page } from '@/types'
import type { DbCtx } from './ctx'

export interface TreeRow { row: Page; depth: number; kids: number; open: boolean }

/** 每一行在这组行里的上级。几行互为上级时断开其中一处，否则它们没有起点，会整圈看不见。 */
export function parents(rows: Page[], prop: string): Map<string, string> {
  const have = new Set(rows.map((r) => r.id)), up = new Map<string, string>(), ok = new Set<string>()
  for (const r of rows) { const x = (r.props?.[prop] as string[] | undefined)?.[0]; if (x && x !== r.id && have.has(x)) up.set(r.id, x) }
  for (const r of rows) {
    const path = new Set<string>()
    let x: string | undefined = r.id
    while (x && !ok.has(x)) { if (path.has(x)) { up.delete(x); break } path.add(x); x = up.get(x) }
    for (const i of path) ok.add(i)
  }
  return up
}

/** 「只筛选上级」：命中的最上层条目，连同它们下面的全部子项（不管子项自己符不符合筛选）。all 已按视图排好序。 */
export function withSubs(hit: Page[], all: Page[], prop: string): Page[] {
  const up = parents(all, prop), hits = new Set(hit.map((r) => r.id)), take = new Map<string, boolean>()
  const ok = (id: string) => {
    const path: string[] = []
    let x = id
    while (!take.has(x) && up.has(x)) { path.push(x); x = up.get(x)! }
    const v = take.get(x) ?? hits.has(x)
    for (const i of [...path, x]) take.set(i, v)
    return v
  }
  return all.filter((r) => ok(r.id))
}

/** 把一组行按「上级项」排成树再拍平。没开子项、或视图选了平铺时原样返回，depth 都是 0。 */
export function useTree(db: DbCtx) {
  const sub = computed(() => { const s = db.page.value?.settings?.subitems, p = s && db.d.props.get(s.parent); return p && !p.deleted_at && db.config.value.sub_show !== 'flat' ? s! : null })
  const memo = () => `gotion:tree:${db.view.value?.id}`
  const read = () => { try { return new Set<string>(JSON.parse(localStorage.getItem(memo()) ?? '[]')) } catch { return new Set<string>() } }
  const opened = ref(read())
  watch(() => db.view.value?.id, () => { opened.value = read() })
  const save = (s: Set<string>) => { opened.value = s; if (s.size) localStorage.setItem(memo(), JSON.stringify([...s].slice(-500))); else localStorage.removeItem(memo()) }
  const expand = (id: string) => { const s = new Set(opened.value); if (!s.delete(id)) s.add(id); save(s) }
  const reveal = (id: string) => save(new Set(opened.value).add(id))
  /** 查找时全部展开：命中的子项不能藏在收起的上级里 */
  const isOpen = (id: string) => !!db.quick.value.trim() || opened.value.has(id)

  /** 逐行回调；tail 在一个展开的上级的子项全部列完之后调用（用来放「新建子项」） */
  function walk(rows: Page[], each: (x: TreeRow) => void, tail?: (parent: Page, depth: number) => void) {
    const s = sub.value
    if (!s) { for (const row of rows) each({ row, depth: 0, kids: 0, open: false }); return }
    const up = parents(rows, s.parent), by = new Map<string, Page[]>()
    for (const r of rows) { const k = up.get(r.id) ?? '', a = by.get(k); if (a) a.push(r); else by.set(k, [r]) }
    const go = (list: Page[], depth: number) => {
      for (const row of list) {
        const kids = by.get(row.id) ?? [], open = isOpen(row.id)
        each({ row, depth, kids: kids.length, open })
        if (open) { go(kids, depth + 1); tail?.(row, depth + 1) }
      }
    }
    go(by.get('') ?? [], 0)
  }
  return { sub, opened, expand, reveal, walk }
}
