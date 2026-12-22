/** 录音与转写。录音不依赖编辑器：中途去看别的页面也继续录，停下时放回开始录的那一页。 */
import type { Editor } from '@tiptap/core'
import { reactive } from 'vue'
import * as Y from 'yjs'
import { ApiError, clientId } from '@/lib/api'
import { ymd } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { insertFiles } from '@/editor/uploads'
import { aiToHtml } from '@/editor/markdown'
import { uploadFile } from '@/store/files'
import { session } from '@/store/session'
import { dismiss, panels, toast, toastError } from '@/store/ui'
import { openDoc } from '@/store/ydocs'
import { stream } from './stream'

export const recording = reactive({ on: false, paused: false, seconds: 0, level: 0, pageId: '' })
let media: MediaRecorder | null = null, parts: Blob[] = [], editor: Editor | null = null, tick = 0, ctx: AudioContext | null = null

const leaving = (e: BeforeUnloadEvent) => e.preventDefault()
export async function startRecording(e: Editor, pageId: string) {
  if (recording.on) { toast(t('已经在录音了')); return }
  if (!navigator.mediaDevices || typeof MediaRecorder === 'undefined') { toast(t('录音需要用 https 或 localhost 打开这个网站'), { kind: 'error' }); return }
  let mic: MediaStream
  try { mic = await navigator.mediaDevices.getUserMedia({ audio: true }) } catch { toast(t('没有拿到麦克风权限，请在地址栏的网站设置里允许'), { kind: 'error' }); return }
  const mimeType = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg'].find((m) => MediaRecorder.isTypeSupported(m))
  media = new MediaRecorder(mic, { mimeType, audioBitsPerSecond: 48_000 })
  parts = []
  editor = e
  media.ondataavailable = (x) => { if (x.data.size) parts.push(x.data) }
  media.start(1000)
  Object.assign(recording, { on: true, paused: false, seconds: 0, level: 0, pageId })
  ctx = new AudioContext()
  const an = ctx.createAnalyser(), buf = new Uint8Array(an.fftSize = 512)
  ctx.createMediaStreamSource(mic).connect(an)
  let last = performance.now()
  tick = window.setInterval(() => {
    const now = performance.now()
    if (!recording.paused) recording.seconds += (now - last) / 1000
    last = now
    an.getByteTimeDomainData(buf)
    recording.level = recording.paused ? 0 : Math.min(1, Math.max(...buf.map((v) => Math.abs(v - 128))) / 60)
  }, 120)
  addEventListener('beforeunload', leaving)
  panels.recording = true
}
export function pauseRecording() { if (!media) return; if (recording.paused) media.resume(); else media.pause(); recording.paused = !recording.paused }
export async function stopRecording(keep = true) {
  if (!media) return
  const m = media, e = editor, { pageId } = recording
  await new Promise<void>((r) => { m.onstop = () => r(); m.stop() })
  m.stream.getTracks().forEach((x) => x.stop())
  clearInterval(tick)
  void ctx?.close()
  removeEventListener('beforeunload', leaving)
  media = editor = ctx = null
  recording.on = panels.recording = false
  if (!keep || !parts.length) return
  const type = m.mimeType.split(';')[0] || 'audio/webm', d = new Date(), pad = (n: number) => String(n).padStart(2, '0')
  const f = new File(parts, `${t('录音')} ${ymd(d)} ${pad(d.getHours())}.${pad(d.getMinutes())}.${type.includes('mp4') ? 'm4a' : type.includes('ogg') ? 'ogg' : 'webm'}`, { type })
  parts = []
  if (e && !e.isDestroyed && e.isEditable) {
    await insertFiles(e, [f], pageId)
    if (session.stt && !e.isDestroyed) await transcribe(e, f.name)
  } else try { await append(pageId, f) } catch (x) { toastError(x); save(f) }
}
/** 那一页已经关掉：直接写进它的正文末尾 */
async function append(pageId: string, f: File) {
  const r = await uploadFile(f, pageId), h = openDoc(pageId)
  try {
    for (let i = 0; !h.synced.value && i < 100; i++) await new Promise((x) => setTimeout(x, 100))
    if (!h.synced.value || h.access.value !== 'write') throw new Error(t('录音没能放回原来的页面，已改为下载到电脑'))
    const el = new Y.XmlElement('audio')
    for (const [k, v] of Object.entries({ id: shortId(), src: r.url, name: r.name, size: r.size })) el.setAttribute(k, v as string)
    h.doc.getXmlFragment('default').push([el])
    toast(t('录音已放到那一页的末尾'), { kind: 'success' })
  } finally { h.release() }
}
function save(f: File) { const a = document.createElement('a'); a.href = URL.createObjectURL(f); a.download = f.name; a.click(); setTimeout(() => URL.revokeObjectURL(a.href), 60_000) }

// ── 转成文字 ─────────────────────────────────────────────
export const clock = (s: number) => { const h = Math.floor(s / 3600), m = Math.floor(s / 60) % 60; return `${h ? h + ':' : ''}${String(m).padStart(2, '0')}:${String(Math.floor(s) % 60).padStart(2, '0')}` }
/** 正在转写的文件地址 */
export const transcribing = reactive(new Set<string>())
interface Part { at: number; text: string }
async function ask(fileId: string): Promise<Part[]> {
  const res = await fetch('/api/ai/transcribe', { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Gotion': '1', 'X-Client-Id': clientId }, body: JSON.stringify({ file_id: fileId }), credentials: 'same-origin' }).catch(() => { throw new ApiError(0, 'network') })
  if (!res.ok) { const b = await res.json().catch(() => ({})); throw new ApiError(res.status, b.code ?? 'network', b.detail, b) }
  const line = (await res.text()).split('\n\n').find((x) => x.startsWith('data: '))
  const r = line ? JSON.parse(line.slice(6)) : { error: t('连接中断') }
  if (r.error) throw new ApiError(502, 'stt_failed', r.error)
  return r.parts.filter((x: Part) => x.text)
}
function find(e: Editor, name: string, src?: string) { let at = -1; e.state.doc.descendants((n, pos) => { if (n.attrs.src && (src ? n.attrs.src === src : n.attrs.name === name)) at = pos }); return at }
/** 把音频块转成文字，放在它下面的折叠块里；配了模型的话再问要不要总结 */
export async function transcribe(e: Editor, name: string, src?: string) {
  const at = find(e, name, src), url: string = at >= 0 ? e.state.doc.nodeAt(at)!.attrs.src : ''
  const id = /^\/api\/files\/([0-9a-f]{32})\//.exec(url)?.[1]
  if (!id || transcribing.has(url)) return
  transcribing.add(url)
  try {
    const parts = await ask(id)
    if (!parts.length) { toast(t('没有听到说话的声音')); return }
    if (e.isDestroyed) { toast(t('那一页已经关掉，文字没有放进去。回到那一页可以重新转写。'), { kind: 'error' }); return }
    const pos = find(e, name, url)
    if (pos < 0) return
    const line = (p: Part) => ({ type: 'paragraph', content: [...(parts.length > 1 ? [{ type: 'text', text: clock(p.at) + ' ', marks: [{ type: 'color', attrs: { color: 'gray' } }] }] : []), { type: 'text', text: p.text }] })
    e.commands.insertContentAt(pos + e.state.doc.nodeAt(pos)!.nodeSize, { type: 'toggle', attrs: { id: shortId(), open: true }, content: [{ type: 'toggleSummary', content: [{ type: 'text', text: t('文字记录') }] }, { type: 'toggleContent', content: parts.map(line) }] })
    if (session.ai) toast(t('已转成文字'), { kind: 'success', ms: 15_000, action: { label: t('总结要点和待办'), run: () => void summarize(e, url, name, parts.map((p) => p.text).join('\n')) } })
  } catch (x) { toastError(x) } finally { transcribing.delete(url) }
}
async function summarize(e: Editor, url: string, name: string, text: string) {
  const note = toast(t('正在总结…'), { ms: 600_000 })
  try {
    const out = await stream('/ai/write', { task: 'minutes', text }, () => {})
    const pos = e.isDestroyed ? -1 : find(e, name, url)
    if (pos >= 0) e.commands.insertContentAt(pos + e.state.doc.nodeAt(pos)!.nodeSize, aiToHtml(out))
  } catch (x) { toastError(x) } finally { dismiss(note) }
}
