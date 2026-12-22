// 接口闭环压测（先用 seed.py 造数）：node tests/load/http.mjs 端口列表 并发 秒数 [只跑哪几类] [团队数] [每表行数]
import cluster from 'node:cluster'
import http from 'node:http'
import { createHash } from 'node:crypto'
const md5 = (s) => createHash('md5').update(s).digest('hex')
const ports = (process.argv[2] ?? '9100').split(',').map(Number), C = Number(process.argv[3] ?? 64), SEC = Number(process.argv[4] ?? 15), only = process.argv[5], TEAMS = Number(process.argv[6] ?? 2000), ROWS = Number(process.argv[7] ?? 5000)
const W = 4, R = (n) => 1 + Math.floor(Math.random() * n)
const OPS = {
  boot: [8, (g) => ['GET', `/api/workspaces/${md5('t' + g)}/boot`]],
  page: [26, (g) => ['GET', `/api/pages/${md5(`tp${g}-${R(200)}`)}`]],
  row: [10, (g) => ['GET', `/api/pages/${md5(`r${g}-${R(ROWS)}`)}`]],
  visit: [8, (g) => ['PUT', `/api/pages/${md5(`tp${g}-${R(200)}`)}/visit`]],
  table: [4, (g) => ['GET', `/api/databases/${md5('d' + g)}`]],
  write: [30, (g) => ['POST', '/api/tx', { workspace_id: md5('t' + g), ops: [{ op: 'page.props', id: md5(`r${g}-${R(ROWS)}`), set: { amt: R(9999), memo: '更新 ' + R(1e6) } }] }]],
  search: [7, (g) => ['GET', `/api/workspaces/${md5('t' + g)}/search?q=${encodeURIComponent(['会议', '客户 ' + R(ROWS), '跟进', '文档' + R(200)][R(4) - 1])}`]],
  backlinks: [7, (g) => ['GET', `/api/pages/${md5(`r${g}-${R(50)}`)}/backlinks`]],
}
if (cluster.isPrimary) {
  const all = {}, errs = {}; let left = W
  for (let i = 0; i < W; i++) cluster.fork().on('message', (m) => {
    for (const [k, v] of Object.entries(m.lat)) (all[k] ??= []).push(...v)
    for (const [k, v] of Object.entries(m.errs)) errs[k] = (errs[k] ?? 0) + v
    if (--left) return
    const q = (a, p) => a[Math.min(a.length - 1, Math.floor(a.length * p))].toFixed(0); let n = 0
    for (const [k, a] of Object.entries(all)) { a.sort((x, y) => x - y); n += a.length; console.log(k.padEnd(10), String(a.length).padStart(7), 'p50', q(a, .5).padStart(5), 'p95', q(a, .95).padStart(5), 'p99', q(a, .99).padStart(5), 'max', q(a, 1).padStart(6), 'ms') }
    console.log(`并发 ${C}  合计 ${n} 次  ${(n / SEC).toFixed(0)} 次/秒  错误`, JSON.stringify(errs)); process.exit()
  })
} else {
  const agent = new http.Agent({ keepAlive: true, maxSockets: 1e4 }), lat = {}, errs = {}, end = Date.now() + SEC * 1000
  const bag = Object.entries(OPS).filter(([k]) => !only || only.split(',').includes(k)).flatMap(([k, [w]]) => Array(w).fill(k))
  const one = () => new Promise((done) => {
    const k = bag[R(bag.length) - 1], g = R(TEAMS), u = (g - 1) * 20 + R(20), [m, path, body] = OPS[k][1](g), t = performance.now(), data = body && JSON.stringify(body)
    const r = http.request({ agent, port: ports[R(ports.length) - 1], method: m, path, headers: { cookie: 'gotion_session=tok' + u, 'x-gotion': '1', 'accept-encoding': 'gzip', ...(data ? { 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) } : {}) }, timeout: 60000 }, (s) => {
      s.on('data', () => {}); s.on('end', () => { if (s.statusCode === 200) (lat[k] ??= []).push(performance.now() - t); else errs[k + ' ' + s.statusCode] = (errs[k + ' ' + s.statusCode] ?? 0) + 1; done() }) })
    r.on('error', (e) => { errs[k + ' ' + e.code] = (errs[k + ' ' + e.code] ?? 0) + 1; setTimeout(done, 50) }); r.end(data)
  })
  await Promise.all(Array.from({ length: Math.ceil(C / W) }, async () => { while (Date.now() < end) await one() }))
  process.send({ lat, errs }, () => process.exit())
}
