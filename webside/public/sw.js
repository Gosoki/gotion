// 离线外壳：静态资源走缓存（文件名带哈希，不会过期），页面导航优先网络、断网用缓存。API 一律不拦截。
const CACHE = 'gotion-shell-v1', LIMIT = 500
/** 每次发版都会产生新文件名，旧的按先进先出清掉，避免越存越多 */
async function keep(req, res) {
  const c = await caches.open(CACHE)
  await c.put(req, res)
  const ks = await c.keys()
  if (ks.length > LIMIT) await Promise.all(ks.filter((k) => k.url.includes('/assets/')).slice(0, ks.length - LIMIT + 50).map((k) => c.delete(k)))
}
self.addEventListener('install', () => self.skipWaiting())
self.addEventListener('activate', (e) => e.waitUntil(caches.keys().then((ks) => Promise.all(ks.filter((k) => k !== CACHE).map((k) => caches.delete(k)))).then(() => self.clients.claim())))
// 页面告诉它有哪些文件是接管之前下载的，缺的补上
self.addEventListener('message', (e) => e.waitUntil(Promise.all(e.data.map(async (u) => { if (!(await caches.match(u))) { const r = await fetch(u); if (r.ok) await keep(u, r) } })).catch(() => {})))
self.addEventListener('fetch', (e) => {
  const url = new URL(e.request.url)
  if (e.request.method !== 'GET' || url.origin !== location.origin || url.pathname.startsWith('/api/') || url.pathname.startsWith('/s/')) return
  if (e.request.mode === 'navigate') {
    e.respondWith(fetch(e.request).then((r) => { if (r.ok) e.waitUntil(keep('/', r.clone())); return r }).catch(() => caches.match('/').then((r) => r || Response.error())))
  } else if (url.pathname.startsWith('/assets/') || /\.(svg|png|webmanifest)$/.test(url.pathname)) {
    e.respondWith(caches.match(e.request).then((hit) => hit || fetch(e.request).then((r) => { if (r.ok) e.waitUntil(keep(e.request, r.clone())); return r })))
  }
})
