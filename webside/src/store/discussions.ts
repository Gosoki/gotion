/** 评论讨论串：按页面加载，实时更新。锚点是 Yjs 相对位置，正文怎么改都跟着走。 */
import { computed, onScopeDispose, ref, shallowReactive } from 'vue'
import { del, get, post, put } from '@/lib/api'
import { newId } from '@/lib/ids'
import type { CommentSeg, Discussion } from '@/types'
import { patchDetail } from './details'
import { onConnected, subscribe } from './socket'
import { unsaved } from './tx'
import { toastError } from './ui'
import { discussionBus } from './workspace'

const map = shallowReactive(new Map<string, Discussion[]>())
export const discussionsOf = (id: string) => map.get(id) ?? []
/** 正在写、还没提交的行内评论 */
export const draft = ref<{ pageId: string; anchor: Discussion['anchor']; quote: string } | null>(null)
/** 鼠标悬停或选中的讨论串，正文里同步加深 */
export const activeThread = ref('')

const count = (id: string) => patchDetail(id, { openComments: discussionsOf(id).filter((d) => !d.resolved_at).length })
function apply(pageId: string, id: string, d: Discussion | null) {
  const old = discussionsOf(pageId), list = old.filter((x) => x.id !== id)
  // 是否静音只有自己知道，推送里不带，沿用原来的
  if (d) { list.push({ ...d, muted: d.muted ?? old.find((x) => x.id === id)?.muted }); list.sort((a, b) => a.created_at - b.created_at) }
  map.set(pageId, list)
  count(pageId)
}
discussionBus.add((m) => { if (map.has(m.page_id)) apply(m.page_id, m.id, m.discussion) })

export function useDiscussions(pageId: string) {
  const load = async () => { await unsaved(pageId)?.settled; return get<Discussion[]>(`/pages/${pageId}/discussions`).then((l) => { map.set(pageId, l); count(pageId) }).catch(() => {}) }
  const off = subscribe(`page:${pageId}`), off2 = onConnected((again) => { if (again) void load() })
  if (!map.has(pageId)) map.set(pageId, [])
  void load()
  onScopeDispose(() => { off(); off2() })
  return computed(() => discussionsOf(pageId))
}
const wrap = async <T>(p: Promise<T>): Promise<T | null> => { try { return await p } catch (e) { toastError(e); return null } }
export async function createDiscussion(pageId: string, body: CommentSeg[], anchor: Discussion['anchor'] = null, quote = ''): Promise<string | null> {
  const id = newId()
  const d = await wrap(post<Discussion>(`/pages/${pageId}/discussions`, { id, anchor, quote: quote || null, body }))
  if (d) apply(pageId, id, d)
  return d ? id : null
}
const push = (pageId: string, id: string, p: Promise<Discussion | null>) => wrap(p).then((d) => { if (d?.id) apply(pageId, id, d); return !!d })
export const reply = (pageId: string, id: string, body: CommentSeg[]) => push(pageId, id, post(`/discussions/${id}/comments`, { body }))
export const resolve = (pageId: string, id: string, resolved: boolean) => push(pageId, id, put(`/discussions/${id}/resolve`, { resolved }))
export const mute = async (pageId: string, d: Discussion) => { const r = await wrap(put<{ muted: boolean }>(`/discussions/${d.id}/mute`, { muted: !d.muted })); if (r) apply(pageId, d.id, { ...discussionsOf(pageId).find((x) => x.id === d.id)!, muted: r.muted }) }
export const editComment = (pageId: string, id: string, cid: string, body: CommentSeg[]) => push(pageId, id, put(`/comments/${cid}`, { body }))
/** 删掉最后一条评论时整个讨论串一起消失，服务端返回 null */
export async function removeComment(pageId: string, id: string, cid: string) { try { apply(pageId, id, (await del<Discussion | null>(`/comments/${cid}`)) ?? null) } catch (e) { toastError(e) } }
export const react = (pageId: string, id: string, cid: string, emoji: string) => push(pageId, id, post(`/comments/${cid}/react`, { emoji }))
