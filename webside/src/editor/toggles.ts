/** 折叠列表的展开状态：只存在本机，不写进文档——你展开不影响别人，只读页面也能展开。 */
import type { NodeViewRenderer } from '@tiptap/core'

const KEY = 'gotion:toggles'
const state: Record<string, 0 | 1> = (() => { try { return JSON.parse(localStorage.getItem(KEY) ?? '{}') } catch { return {} } })()
const subs = new Map<string, Set<() => void>>()
export const isOpen = (id: string, def = false) => (id in state ? !!state[id] : def)
export function setOpen(id: string, v: boolean) {
  if (!id) return
  delete state[id]
  state[id] = v ? 1 : 0
  const ks = Object.keys(state)
  if (ks.length > 3000) for (const k of ks.slice(0, 500)) delete state[k]
  try { localStorage.setItem(KEY, JSON.stringify(state)) } catch { /* 存储已满时仅本次有效 */ }
  subs.get(id)?.forEach((f) => f())
}

export const toggleView: NodeViewRenderer = ({ node }) => {
  const dom = document.createElement('div'), btn = document.createElement('button'), body = document.createElement('div')
  dom.className = 'toggle'
  btn.className = 'toggle-btn'
  btn.contentEditable = 'false'
  btn.type = 'button'
  btn.innerHTML = '<svg viewBox="0 0 16 16" width="14" height="14" fill="currentColor"><path d="M5.6 3.3v9.4a.5.5 0 0 0 .77.42l7.1-4.7a.5.5 0 0 0 0-.84l-7.1-4.7a.5.5 0 0 0-.77.42Z"/></svg>'
  body.className = 'toggle-body'
  dom.append(btn, body)
  let cur = node, sub = ''
  const paint = () => {
    const o = isOpen(cur.attrs.id, cur.attrs.open === true)
    dom.classList.toggle('open', o)
    btn.setAttribute('aria-expanded', String(o))
    dom.dataset.level = String(cur.attrs.level ?? 0)
    for (const [k, d] of [['id', 'id'], ['color', 'fg'], ['bg', 'bg']] as const) if (cur.attrs[k]) dom.dataset[d] = cur.attrs[k]; else delete dom.dataset[d]
  }
  const listen = () => {
    if (sub === cur.attrs.id) return
    subs.get(sub)?.delete(paint)
    sub = cur.attrs.id
    if (sub) { if (!subs.has(sub)) subs.set(sub, new Set()); subs.get(sub)!.add(paint) }
  }
  btn.onmousedown = (e) => e.preventDefault()
  btn.onclick = () => setOpen(cur.attrs.id, !dom.classList.contains('open'))
  listen()
  paint()
  return {
    dom, contentDOM: body,
    update: (n) => { if (n.type !== cur.type) return false; cur = n; listen(); paint(); return true },
    ignoreMutation: (m) => m.type !== 'selection' && (m.target === dom || btn.contains(m.target)),
    stopEvent: (e) => btn.contains(e.target as Node) && !e.type.startsWith('drag'),
    destroy: () => { subs.get(sub)?.delete(paint) },
  }
}
