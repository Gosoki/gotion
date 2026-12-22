/** 页面导航：整页、侧边预览（可当分屏用）、居中预览、新标签页。预览状态写进网址，可后退、可分享。 */
import { computed, ref } from 'vue'
import { router } from '@/router'
import { mod } from '@/lib/util'
import { isId } from '@/lib/ids'
import { holdKeys } from '@/lib/typeahead'
import { rec } from './records'
import { isMobile } from './ui'

export type OpenMode = 'full' | 'side' | 'center' | 'tab'
export const pagePath = (id: string) => `/p/${id}`
export const pageUrl = (id: string, hash = '') => `${location.origin}${pagePath(id)}${hash ? '#' + hash : ''}`

const route = router.currentRoute
export const currentPageId = computed(() => (route.value.name === 'page' ? String(route.value.params.id) : ''))
export const peek = computed<{ id: string; as: 'side' | 'center' } | null>(() => {
  const id = route.value.query.peek
  return isId(id) ? { id, as: route.value.query.as === 'center' ? 'center' : 'side' } : null
})
/** 当前正在操作的页面：预览优先。 */
export const activePageId = computed(() => peek.value?.id ?? currentPageId.value)

/** 公开站点模式：所有链接都留在公开地址里，权限一律按「只读」算。 */
export const publicView = ref<{ url: (id: string) => string } | null>(null)

export function openPage(id: string, mode: OpenMode = 'full', hash = '') {
  if (publicView.value) { const u = publicView.value.url(id) + (hash ? '#' + hash : ''); if (mode === 'tab') open(u, '_blank'); else void router.push(u); return }
  if (mode === 'tab') { open(pageUrl(id, hash), '_blank'); return }
  const r = rec.get(id)
  // 刚建的页面会自动聚焦标题；画出来之前先接住键盘，否则手快时字会丢，回车还会再点一次「新页面」
  if (r && !r.title && Date.now() - r.created_at < 1000 && !isMobile.value) holdKeys()
  if (mode === 'full' || isMobile.value) { void router.push({ path: pagePath(id), hash: hash ? '#' + hash : '' }); return }
  if (id === currentPageId.value) return
  void router.push({ query: { ...route.value.query, peek: id, as: mode === 'center' ? 'center' : undefined }, hash: hash ? '#' + hash : '' })
}
export function closePeek() {
  const { peek: _, as: __, ...q } = route.value.query
  void router.push({ query: q })
}
export const setPeekMode = (as: 'side' | 'center') => router.replace({ query: { ...route.value.query, as: as === 'center' ? 'center' : undefined } })
/** 点链接时按修饰键决定打开方式：⌘ 新标签、⌥ 侧边。 */
export function clickMode(e: MouseEvent, base: OpenMode = 'full'): OpenMode {
  return mod(e) || e.button === 1 ? 'tab' : e.altKey ? 'side' : base
}
