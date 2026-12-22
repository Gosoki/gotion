import { upload } from '@/lib/api'
import { t } from '@/lib/i18n'
import { fileSize } from '@/lib/util'
import type { FileInfo } from '@/types'
import { ws } from './records'
import { session } from './session'
import { dismiss, toast } from './ui'

export async function uploadFile(f: File, pageId?: string, onProgress?: (r: number) => void): Promise<FileInfo> {
  if (f.size > session.maxUploadMb * 1048576) throw new Error(t('「{name}」超过 {n} MB 的上限', { name: f.name, n: session.maxUploadMb }))
  const form = new FormData()
  form.append('file', f, f.name || 'file')
  form.append('workspace_id', ws.info!.id)
  if (pageId) form.append('page_id', pageId)
  // 大文件才显示进度提示，小图秒传不打扰
  const note = !onProgress && f.size > 3_000_000 ? toast(t('正在上传 {name}（{size}）', { name: f.name, size: fileSize(f.size) }), { progress: 0 }) : null
  try { return await upload<FileInfo>('/files', form, (r) => { onProgress?.(r); if (note) note.progress = r }) } finally { if (note) dismiss(note) }
}
/** 图片按显示尺寸取缩略图；外链与动图原样使用。 */
export const thumb = (url: string, w: number) => (url.startsWith('/api/files/') && !/\.(gif|svg)$/i.test(url) ? `${url}?w=${Math.round(w * Math.min(2, devicePixelRatio || 1))}` : url)
