import type { Editor } from '@tiptap/core'
import { shallowReactive } from 'vue'
import { shortId } from '@/lib/ids'
import { uploadFile } from '@/store/files'
import { toastError } from '@/store/ui'

/** 上传中的文件：预览图和进度只在本机显示，写进文档的只有最终地址。 */
export const uploads = shallowReactive(new Map<string, { name: string; progress: number; preview?: string }>())
const kindOf = (f: File) => (/^image\//.test(f.type) ? 'image' : /^video\//.test(f.type) ? 'video' : /^audio\//.test(f.type) ? 'audio' : 'file')

function find(editor: Editor, id: string): number {
  let at = -1
  editor.state.doc.descendants((n, pos) => { if (at < 0 && n.attrs.id === id) at = pos; return at < 0 })
  return at
}
export async function insertFiles(editor: Editor, files: File[], pageId: string, at?: number, replace?: { from: number; to: number }) {
  const items = files.map((f) => ({ f, id: shortId(), type: kindOf(f) }))
  for (const x of items) uploads.set(x.id, { name: x.f.name, progress: 0, preview: x.type === 'image' ? URL.createObjectURL(x.f) : undefined })
  const nodes = items.map((x) => ({ type: x.type, attrs: { id: x.id, src: null, name: x.f.name, size: x.f.size } }))
  if (replace) editor.chain().insertContentAt(replace, nodes).run()
  else editor.chain().insertContentAt(at ?? editor.state.selection.to, nodes).run()
  await Promise.all(items.map((x) => run(editor, x.f, x.id, pageId)))
}
export async function run(editor: Editor, f: File, id: string, pageId: string) {
  if (!uploads.has(id)) uploads.set(id, { name: f.name, progress: 0, preview: /^image\//.test(f.type) ? URL.createObjectURL(f) : undefined })
  try {
    const r = await uploadFile(f, pageId, (p) => { const u = uploads.get(id); if (u) uploads.set(id, { ...u, progress: p }) })
    if (editor.isDestroyed) return
    const pos = find(editor, id)
    if (pos >= 0) editor.view.dispatch(editor.state.tr.setNodeMarkup(pos, undefined, { ...editor.state.doc.nodeAt(pos)!.attrs, src: r.url, name: r.name, size: r.size, ...('crop' in editor.state.doc.nodeAt(pos)!.attrs ? { crop: null } : {}) }))
  } catch (e) {
    toastError(e)
    if (!editor.isDestroyed) { const pos = find(editor, id); if (pos >= 0) editor.view.dispatch(editor.state.tr.delete(pos, pos + editor.state.doc.nodeAt(pos)!.nodeSize)) }
  } finally {
    const u = uploads.get(id)
    if (u?.preview) setTimeout(() => URL.revokeObjectURL(u.preview!), 4000)
    uploads.delete(id)
  }
}
