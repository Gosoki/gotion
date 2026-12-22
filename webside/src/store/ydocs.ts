import { ref, shallowRef, type Ref } from 'vue'
import * as Y from 'yjs'
import { IndexeddbPersistence } from 'y-indexeddb'
import { Awareness, applyAwarenessUpdate, encodeAwarenessUpdate, removeAwarenessStates } from 'y-protocols/awareness'
import { clientId } from '@/lib/api'
import { attachDoc, FRAME, online, onConnected, sendFrame } from './socket'
import { session } from './session'
import { unsaved } from './tx'

export interface DocHandle {
  id: string
  doc: Y.Doc
  awareness: Awareness
  /** 本地缓存或服务端任一就绪即可显示 */
  ready: Ref<boolean>
  synced: Ref<boolean>
  access: Ref<'write' | 'read' | 'none' | null>
  /** 有尚未被服务端确认落盘的修改 */
  pending: Ref<boolean>
  release: () => void
}
interface Entry extends DocHandle { refs: number; destroy: () => void; gc?: ReturnType<typeof setTimeout> }

const open = new Map<string, Entry>()
export const pendingDocs = shallowRef(new Set<string>())
const REMOTE = Symbol('remote')

/** 打开（或复用）一篇正文。离开页面后保留 30 秒，来回切换不用重新加载。 */
export function openDoc(id: string, pageId = id): DocHandle {
  let e = open.get(id)
  if (!e) open.set(id, (e = create(id, pageId)))
  clearTimeout(e.gc)
  e.refs++
  const entry = e
  let released = false
  return {
    ...entry,
    release() {
      if (released) return
      released = true
      if (--entry.refs === 0) {
        entry.awareness.setLocalState(null)
        entry.gc = setTimeout(() => { if (!entry.refs && !entry.pending.value) { entry.destroy(); open.delete(id) } }, 30_000)
      }
    },
  }
}

function create(id: string, pageId: string): Entry {
  const doc = new Y.Doc()
  const awareness = new Awareness(doc)
  awareness.setLocalState(null)
  const ready = ref(false), synced = ref(false), access = ref<'write' | 'read' | 'none' | null>(null), pending = ref(false)
  const idb = new IndexeddbPersistence(`gotion-doc-${session.user?.id}-${id}`, doc)
  // 刚新建的空白页不用等服务端，断网时也能马上写
  const made = unsaved(id)?.op
  if (made?.op === 'page.create' && !made.content && !made.markdown && !made.template_id) ready.value = true
  // 空文档也要记住「同步过」，否则离线打开时分不清是空的还是没下载过
  // 先读完本地存的内容再和服务端对账，否则离线时写的那些不会被发现、也就不会上传。本地库打不开就不等了
  let stored = false
  const loaded = Promise.race([idb.whenSynced.then(() => { stored = true }), new Promise((r) => setTimeout(r, 3000))]).catch(() => {})
  idb.whenSynced.then(async () => { if (doc.getXmlFragment('default').length || await idb.get('synced')) ready.value = true }).catch(() => {})

  let buffer: Uint8Array[] = []
  let flushTimer: ReturnType<typeof setTimeout> | undefined
  let inflight = 0
  const mark = () => {
    pending.value = buffer.length > 0 || inflight > 0
    const s = new Set(pendingDocs.value)
    if (pending.value) s.add(id)
    else s.delete(id)
    pendingDocs.value = s
  }
  const flush = () => {
    flushTimer = undefined
    if (!buffer.length || !synced.value || access.value !== 'write') return
    const merged = buffer.length === 1 ? buffer[0]! : Y.mergeUpdates(buffer)
    if (sendFrame(FRAME.UPDATE, id, merged)) { buffer = []; inflight++; mark() }
  }
  doc.on('update', (u: Uint8Array, origin: unknown) => {
    if (origin === REMOTE || origin === idb) return
    buffer.push(u)
    mark()
    flushTimer ??= setTimeout(flush, 120)
  })
  let seen: Uint8Array = EMPTY  // 服务端最近一次给的内容，用来判断本地的删除是不是新的
  const sync = async () => {
    await loaded
    const wait = unsaved(id)
    if (wait && !(await wait.settled)) return
    if (gone || !online.value) return  // 断开了就等下次连上再来
    inflight = 0
    synced.value = false
    // 同步块的正文是独立文档：第一次打开时登记它属于哪个页面，权限跟着那个页面走
    if (pageId !== id) sendFrame(FRAME.BIND, id, new TextEncoder().encode(pageId))
    sendFrame(FRAME.SYNC, id, Y.encodeStateVector(doc))
  }
  const detach = attachDoc(id, (kind, data) => {
    if (kind === FRAME.DENIED) {
      access.value = new TextDecoder().decode(data) as 'write' | 'read' | 'none'
      if (access.value === 'none') { ready.value = false; idb.clearData() }
    } else if (kind === FRAME.SYNC) {
      if (data.length > 2) Y.applyUpdate(doc, data, REMOTE)
      seen = data.length > 2 ? data : EMPTY
      ready.value = true
      void idb.set('synced', 1).catch(() => {})
    } else if (kind === FRAME.VECTOR) {
      synced.value = true
      buffer = []
      // 服务端缺的（离线期间写的、断线时没确认的）一次补齐；CRDT 合并重复无副作用
      const missing = Y.encodeStateAsUpdate(doc, data)
      if (access.value === 'write' && missing.length > 2 && hasNews(missing, seen)) { if (sendFrame(FRAME.UPDATE, id, missing)) inflight++ }
      mark()
      if (awareness.getLocalState()) sendAwareness([doc.clientID])
    } else if (kind === FRAME.UPDATE) {
      Y.applyUpdate(doc, data, REMOTE)
    } else if (kind === FRAME.ACK) {
      inflight = Math.max(0, inflight - 1)
      mark()
      if (buffer.length) flush()
    } else if (kind === FRAME.AWARENESS) {
      const before = new Set(awareness.getStates().keys())
      applyAwarenessUpdate(awareness, data, REMOTE)
      // 有新人加入：把自己的光标也告诉对方
      if (awareness.getLocalState() && [...awareness.getStates().keys()].some((k) => !before.has(k))) sendAwareness([doc.clientID])
    } else if (kind === FRAME.LEAVE) {
      const cid = new TextDecoder().decode(data)
      removeAwarenessStates(awareness, [...awareness.getStates()].filter(([k, s]) => k !== doc.clientID && s.conn === cid).map(([k]) => k), REMOTE)
    }
  })
  const sendAwareness = (ids: number[]) => sendFrame(FRAME.AWARENESS, id, encodeAwarenessUpdate(awareness, ids))
  let awTimer: ReturnType<typeof setTimeout> | undefined
  awareness.on('update', (_: unknown, origin: unknown) => {
    if (origin === REMOTE) return
    awTimer ??= setTimeout(() => { awTimer = undefined; sendAwareness([doc.clientID]) }, 60)
  })
  let gone = false
  const off = onConnected(() => void sync())
  if (online.value) void sync()
  // 本地库读得特别慢、已经先对过账的：读完再对一次
  void loaded.then(() => { if (!stored) void idb.whenSynced.then(() => { if (online.value) void sync() }) })

  return {
    id, doc, awareness, ready, synced, access, pending, refs: 0, release: () => {},
    destroy() {
      clearTimeout(flushTimer)
      flush()
      gone = true
      off()
      detach()
      awareness.destroy()
      idb.destroy()
      doc.destroy()
    },
  }
}

const EMPTY = new Uint8Array([0, 0])
type Ranges = Map<number, { clock: number; len: number }[]>
/** 增量总会带上完整的删除集：有新内容，或有服务端还不知道的删除，才值得发。否则光是打开页面就会被记成编辑过。 */
export function hasNews(mine: Uint8Array, theirs: Uint8Array): boolean {
  const a = Y.decodeUpdate(mine)
  if (a.structs.length) return true
  const known = (Y.decodeUpdate(theirs).ds as any).clients as Ranges
  for (const [client, list] of (a.ds as any).clients as Ranges) {
    const have = [...(known.get(client) ?? [])].sort((x, y) => x.clock - y.clock)
    for (const r of list) {
      let at = r.clock
      for (const h of have) if (h.clock <= at && h.clock + h.len > at) at = h.clock + h.len
      if (at < r.clock + r.len) return true
    }
  }
  return false
}

/** 固定几种容易分辨的颜色；连续取色相会让两个人看起来一样 */
const PEOPLE = ['#2f7f6e', '#c4553d', '#3a6fc4', '#8a56b8', '#c0792a', '#b8457a', '#5b7a2b', '#2b8aa3', '#94593a', '#5a5fc7', '#a63f52', '#4b7d8c']
export const userColor = (id: string) => PEOPLE[[...id].reduce((h, c) => (h * 31 + c.charCodeAt(0)) >>> 0, 7) % PEOPLE.length]!
export function announce(h: DocHandle, field: Record<string, unknown> = {}) {
  const u = session.user
  if (u) h.awareness.setLocalState({ ...(h.awareness.getLocalState() ?? {}), conn: clientId, user: { id: u.id, name: u.name, avatar: u.avatar, color: userColor(u.id) }, ...field })
}
/** 等还没确认的正文提交完，最多 ms 毫秒；返回是否都提交了 */
export async function flushDocs(ms: number): Promise<boolean> {
  for (const end = Date.now() + ms; pendingDocs.value.size && Date.now() < end;) await new Promise((r) => setTimeout(r, 100))
  return !pendingDocs.value.size
}
export function closeAllDocs() { for (const e of open.values()) { clearTimeout(e.gc); e.destroy() } open.clear() }
