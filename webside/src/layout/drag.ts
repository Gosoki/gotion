import { ref } from 'vue'
import { pageUrl } from '@/store/nav'
import { rec } from '@/store/records'
import { pageTitle } from '@/store/workspace'

/** 正在拖动的页面 id。侧边栏、看板卡片、编辑器之间可以互相拖放。 */
export const draggedPages = ref<string[]>([])
export function dragPages(ids: string[], e: DragEvent) {
  draggedPages.value = ids
  const dt = e.dataTransfer!
  dt.effectAllowed = 'all'
  dt.setData('application/x-gotion-pages', JSON.stringify(ids))
  dt.setData('text/uri-list', ids.map((i) => pageUrl(i)).join('\n'))
  dt.setData('text/plain', ids.map((i) => pageUrl(i)).join('\n'))
  const ghost = document.createElement('div')
  ghost.style.cssText = 'position:fixed;top:-99px;left:0;padding:5px 11px;border-radius:7px;background:var(--bg-raise);color:var(--fg);box-shadow:var(--shadow-2);font:500 13px var(--font);max-width:240px;overflow:hidden;white-space:nowrap;text-overflow:ellipsis'
  ghost.textContent = ids.length > 1 ? `${pageTitle(rec.get(ids[0]!))} +${ids.length - 1}` : pageTitle(rec.get(ids[0]!))
  document.body.append(ghost)
  dt.setDragImage(ghost, -8, 12)
  setTimeout(() => ghost.remove())
}
export const endDrag = () => { draggedPages.value = [] }
if (typeof window !== 'undefined') addEventListener('dragend', endDrag)
