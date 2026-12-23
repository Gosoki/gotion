/** 每张表的每一行被谁链接。用到「反向链接」列才向服务端要，之后随链接变化自动刷新。 */
import { reactive } from 'vue'
import { get } from '@/lib/api'
import { debounce } from '@/lib/util'
import type { Page } from '@/types'
import { rec } from './records'
import { onConnected, onMessage } from './socket'

const EMPTY: string[] = []
const tables = reactive(new Map<string, Record<string, string[]>>())
const asked = new Set<string>(), stale = new Set<string>()
const refresh = debounce(() => { const l = [...stale]; stale.clear(); for (const id of l) void load(id) }, 250)

async function load(id: string) {
  try { const r = await get(`/databases/${id}/backlinks`); if (asked.has(id)) tables.set(id, r) } catch { /* 断网或没有权限：先不显示，连上后会再取 */ }
}
export function backlinksOf(row: Page): string[] {
  const id = row.from ?? row.db_id  // 合并进来的条目，问它自己那张表
  if (!id) return EMPTY
  if (!asked.has(id)) { asked.add(id); stale.add(id); refresh() }
  return tables.get(id)?.[row.id] ?? EMPTY
}
export function resetBacklinks() { asked.clear(); stale.clear(); tables.clear() }
onMessage((m) => {
  if (m.type !== 'links' || !asked.size) return
  for (const t of m.targets as string[]) { const id = rec.get(t)?.db_id; if (id && asked.has(id)) stale.add(id) }
  if (stale.size) refresh()
})
onConnected((again) => { if (again) { for (const id of asked) stale.add(id); refresh() } })
