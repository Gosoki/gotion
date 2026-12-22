/** 卡片上的正文摘录：成批取，正文改过（updated_at 变了）就重取。 */
import { reactive } from 'vue'
import { post } from '@/lib/api'
import type { Page } from '@/types'

const cache = reactive(new Map<string, { at: number; text: string }>()), want = new Map<string, number>()
let timer = 0
async function flush() {
  timer = 0
  const batch = [...want].slice(0, 300)
  for (const [id] of batch) want.delete(id)
  if (want.size) timer = window.setTimeout(flush)
  try {
    const r = await post<Record<string, string>>('/pages/excerpts', { ids: batch.map(([id]) => id) })
    for (const [id, at] of batch) cache.set(id, { at, text: r[id] ?? '' })
  } catch { /* 离线时先不显示，下次渲染再取 */ }
}
export const excerpt = (id: string) => cache.get(id)?.text ?? ''
export function needExcerpt(p: Page) {
  if (cache.get(p.id)?.at === p.updated_at || want.get(p.id) === p.updated_at) return
  want.set(p.id, p.updated_at)
  timer ||= window.setTimeout(flush, 60)
}
