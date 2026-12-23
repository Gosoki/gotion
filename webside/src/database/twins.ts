import { listed } from '@/store/records'
import type { Page } from '@/types'

/** 全半角、大小写、空格不同也算同名 */
export const nameKey = (s: string) => s.normalize('NFKC').toLowerCase().replace(/\s+/g, '')
/** 同名的条目归成组，只留两条以上的 */
export function twins(rows: Page[]): Map<string, Page[]> {
  const by = new Map<string, Page[]>()
  for (const r of rows) { const k = listed(r) ? nameKey(r.title) : ''; if (k) by.get(k)?.push(r) ?? by.set(k, [r]) }
  for (const [k, l] of by) if (l.length < 2) by.delete(k)
  return by
}
