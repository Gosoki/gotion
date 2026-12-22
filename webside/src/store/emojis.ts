/** 工作区自定义表情。用的地方存图片地址，正文里另外带上名字，导出和朗读时用。 */
import { del, post } from '@/lib/api'
import { uploadFile } from './files'
import { ws } from './records'

export interface CustomEmoji { id: string; name: string; url: string; created_by: string }
export const isCustom = (s: string) => s.startsWith('/api/files/')
export const emojiName = (url: string) => ws.emojis.find((e) => e.url === url)?.name ?? ''
/** 选中的表情怎么放进正文 */
export const emojiContent = (u: string) => (isCustom(u) ? { type: 'mention', attrs: { kind: 'emoji', id: u, label: emojiName(u) } } : u)
export const findEmojis = (q: string) => ws.emojis.filter((e) => e.name.includes(q.trim().toLowerCase().replace(/\s+/g, '_')))
const put = (l: CustomEmoji[]) => { ws.emojis = l.sort((a, b) => a.name.localeCompare(b.name)) }
export async function addEmoji(f: File, name: string): Promise<CustomEmoji> {
  const e = await post<CustomEmoji>(`/workspaces/${ws.info!.id}/emojis`, { name, file_id: (await uploadFile(f)).id })
  put([...ws.emojis.filter((x) => x.id !== e.id), e])
  return e
}
export async function removeEmoji(id: string) { await del(`/workspaces/${ws.info!.id}/emojis/${id}`); put(ws.emojis.filter((x) => x.id !== id)) }
