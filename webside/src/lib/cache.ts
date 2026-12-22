/** 极简 IndexedDB 键值缓存：上次的工作区快照与离线队列。读写失败时静默降级为「没有缓存」。 */
let opening: Promise<IDBDatabase | null> | null = null

function open(): Promise<IDBDatabase | null> {
  opening ??= new Promise((resolve) => {
    try {
      const r = indexedDB.open('gotion-cache', 1)
      r.onupgradeneeded = () => r.result.createObjectStore('kv')
      r.onsuccess = () => resolve(r.result)
      r.onerror = () => resolve(null)
    } catch { resolve(null) }
  })
  return opening
}

async function run<T>(mode: IDBTransactionMode, fn: (s: IDBObjectStore) => IDBRequest<T>): Promise<T | undefined> {
  const db = await open()
  if (!db) return undefined
  return new Promise((resolve) => {
    try {
      const r = fn(db.transaction('kv', mode).objectStore('kv'))
      r.onsuccess = () => resolve(r.result)
      r.onerror = () => resolve(undefined)
    } catch { resolve(undefined) }
  })
}

export const cacheGet = <T>(k: string) => run<T>('readonly', (s) => s.get(k))
export const cacheSet = (k: string, v: unknown) => run('readwrite', (s) => s.put(v, k))
export const cacheDel = (k: string) => run('readwrite', (s) => s.delete(k))
export const cacheKeys = async (prefix: string) => ((await run('readonly', (s) => s.getAllKeys())) ?? []).map(String).filter((k) => k.startsWith(prefix))
/** 取出并删除，在同一个事务里完成：两个标签页同时来取，只有一个拿得到。 */
export async function cacheTake<T>(k: string): Promise<T | undefined> {
  const db = await open()
  if (!db) return undefined
  return new Promise((resolve) => {
    const s = db.transaction('kv', 'readwrite').objectStore('kv'), r = s.get(k)
    r.onsuccess = () => { s.delete(k); resolve(r.result) }
    r.onerror = () => resolve(undefined)
  })
}

/** 退出登录时清掉本机所有缓存内容，避免下一个使用者看到。 */
export async function cacheWipe() {
  await run('readwrite', (s) => s.clear())
  try {
    for (const d of (await indexedDB.databases?.()) ?? []) if (d.name?.startsWith('gotion-doc-')) indexedDB.deleteDatabase(d.name)
  } catch { /* 旧浏览器不支持枚举 */ }
}
