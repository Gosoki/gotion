import { computed, ref } from 'vue'
import { clientId } from '@/lib/api'

export const FRAME = { SYNC: 1, UPDATE: 2, AWARENESS: 3, LEAVE: 4, VECTOR: 5, DENIED: 6, ACK: 7, BIND: 8 } as const
export const online = ref(false)
/** 首次连接有结果之前不显示「离线」，避免首屏闪一下。 */
export const settled = ref(false)
export const offline = computed(() => settled.value && !online.value)

type DocHandler = (kind: number, data: Uint8Array) => void
let ws: WebSocket | null = null
let workspace = ''
let retry = 0
let timer: ReturnType<typeof setTimeout> | undefined
let ping: ReturnType<typeof setInterval> | undefined
let lastPong = 0
const topics = new Map<string, number>()
const docs = new Map<string, DocHandler>()
const listeners = new Set<(m: any) => void>()
const onOpen = new Set<(again: boolean) => void>()
let opened = 0

const enc = new TextEncoder()
const dec = new TextDecoder()

export function connect(ws_id: string) {
  if (workspace === ws_id && ws && ws.readyState <= 1) return
  disconnect()
  workspace = ws_id
  opened = 0
  open()
}
export function disconnect() {
  workspace = ''
  clearTimeout(timer)
  clearInterval(ping)
  const w = ws
  ws = null
  w?.close()
  online.value = false
}

function open() {
  if (!workspace) return
  const s = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/api/ws?workspace=${workspace}&client=${clientId}`)
  s.binaryType = 'arraybuffer'
  ws = s
  s.onopen = () => {
    if (ws !== s) return
    retry = 0
    lastPong = Date.now()
    online.value = settled.value = true
    for (const x of topics.keys()) s.send(JSON.stringify({ t: 'sub', topic: x }))
    clearInterval(ping)
    ping = setInterval(() => {
      if (Date.now() - lastPong > 45_000) s.close()  // 半开连接：对端已消失但 TCP 未断
      else s.send('{"t":"ping"}')
    }, 15_000)
    const again = opened++ > 0
    for (const f of onOpen) f(again)
  }
  s.onmessage = (e) => {
    if (ws !== s) return
    if (typeof e.data === 'string') {
      const m = JSON.parse(e.data)
      if (m.type === 'pong') lastPong = Date.now()
      else for (const f of listeners) f(m)
    } else {
      const b = new Uint8Array(e.data)
      docs.get(dec.decode(b.subarray(1, 33)))?.(b[0]!, b.subarray(33))
    }
  }
  s.onclose = (e) => {
    if (ws !== s) return
    ws = null
    clearInterval(ping)
    online.value = false
    settled.value = true
    if (e.code === 4401 || e.code === 4403) { for (const f of listeners) f({ type: 'session' }); return }  // 登录失效或被移出：不重连，去确认一次身份
    timer = setTimeout(open, Math.min(15_000, 500 * 2 ** retry++) * (0.7 + Math.random() * 0.6))
  }
}
if (typeof window !== 'undefined') {
  const kick = () => { if (workspace && !ws) { clearTimeout(timer); retry = 0; open() } }
  addEventListener('online', kick)
  document.addEventListener('visibilitychange', () => { if (!document.hidden) kick() })
}

export function onMessage(f: (m: any) => void) { listeners.add(f); return () => listeners.delete(f) }
/** again=true 表示是断线重连：期间可能漏掉事件，订阅者应重新拉取。 */
export function onConnected(f: (again: boolean) => void) { onOpen.add(f); return () => onOpen.delete(f) }

export function subscribe(topic: string): () => void {
  const n = topics.get(topic) ?? 0
  topics.set(topic, n + 1)
  if (!n && ws?.readyState === 1) ws.send(JSON.stringify({ t: 'sub', topic }))
  let done = false
  return () => {
    if (done) return
    done = true
    const k = (topics.get(topic) ?? 1) - 1
    if (k) topics.set(topic, k)
    else { topics.delete(topic); if (ws?.readyState === 1) ws.send(JSON.stringify({ t: 'unsub', topic })) }
  }
}
export function attachDoc(id: string, h: DocHandler) { docs.set(id, h); return () => { docs.delete(id); sendFrame(FRAME.LEAVE, id) } }
export function sendFrame(kind: number, id: string, data: Uint8Array = new Uint8Array()): boolean {
  if (ws?.readyState !== 1) return false
  const b = new Uint8Array(33 + data.length)
  b[0] = kind
  b.set(enc.encode(id), 1)
  b.set(data, 33)
  ws.send(b)
  return true
}
