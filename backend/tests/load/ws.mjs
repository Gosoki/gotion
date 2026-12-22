// 长连接压测（先用 seed.py 造数）：每条连接订阅自己团队的表，写入带时间戳，统计送达率与延迟
// node tests/load/ws.mjs 端口列表 团队数(每队 20 人) 每秒写入次数 秒数 [每表行数]
import cluster from 'node:cluster'
import net from 'node:net'
import http from 'node:http'
import { createHash } from 'node:crypto'
const md5 = (s) => createHash('md5').update(s).digest('hex'), R = (n) => 1 + Math.floor(Math.random() * n), sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const ports = process.argv[2].split(',').map(Number), TEAMS = +process.argv[3], RATE = +process.argv[4], SEC = +process.argv[5], W = 6
const q = (a, p) => a.length ? a[Math.min(a.length - 1, Math.floor(a.length * p))].toFixed(0) : '-'
if (cluster.isPrimary) {
  const st = { open: 0, ready: 0, got: 0, bad: 0, lat: [], sent: 0, werr: 0 }; let ready = 0, done = 0; const t0 = Date.now(), ws = []
  for (let i = 0; i < W; i++) { const w = cluster.fork({ PART: i }); ws.push(w); w.on('message', (m) => {
    if (m.t === 'ready') { st.open += m.open; st.bad += m.bad; if (++ready === W) { console.log(`已连接 ${st.open}，失败 ${st.bad}，用时 ${((Date.now() - t0) / 1000).toFixed(1)}s`); setTimeout(() => ws.forEach((x) => x.send('go')), 2000) } }
    if (m.t === 'end') { st.got += m.got; st.sent += m.sent; st.werr += m.werr; st.lat.push(...m.lat); st.closed = (st.closed ?? 0) + m.closed; if (++done === W) { st.lat.sort((a, b) => a - b); console.log(`写入 ${st.sent}（失败 ${st.werr}），应送达 ${st.sent * 20}，实到 ${st.got}，中途断开 ${st.closed}；送达延迟 p50 ${q(st.lat, .5)} p95 ${q(st.lat, .95)} p99 ${q(st.lat, .99)} max ${q(st.lat, 1)} ms`); process.exit() } }
  }) }
} else {
  const part = +process.env.PART, lat = []; let open = 0, bad = 0, got = 0, sent = 0, werr = 0, closed = 0
  const frame = (s) => { const b = Buffer.from(s), h = b.length < 126 ? Buffer.from([0x81, 0x80 | b.length, 0, 0, 0, 0]) : Buffer.from([0x81, 0xfe, b.length >> 8, b.length & 255, 0, 0, 0, 0]); return Buffer.concat([h, b]) }
  const connect = (g, k) => new Promise((ok) => {
    const u = (g - 1) * 20 + k, port = ports[(g * 7 + k) % ports.length], s = net.connect(port, '127.0.0.1'); let up = false, buf = Buffer.alloc(0)
    s.setNoDelay(true)
    s.on('connect', () => s.write(`GET /api/ws?workspace=${md5('t' + g)}&client=c${u} HTTP/1.1\r\nHost: 127.0.0.1:${port}\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Key: ${Buffer.from(md5('' + u).slice(0, 16)).toString('base64')}\r\nSec-WebSocket-Version: 13\r\nCookie: gotion_session=tok${u}\r\n\r\n`))
    s.on('data', (d) => {
      buf = buf.length ? Buffer.concat([buf, d]) : d
      if (!up) { const i = buf.indexOf('\r\n\r\n'); if (i < 0) return; if (!buf.subarray(0, 12).toString().includes('101')) { bad++; s.destroy(); return ok() } up = true; open++; buf = buf.subarray(i + 4); s.write(frame(JSON.stringify({ t: 'sub', topic: 'db:' + md5('d' + g) }))); ok() }
      while (buf.length >= 2) {
        let n = buf[1] & 127, o = 2; if (n === 126) { if (buf.length < 4) break; n = buf.readUInt16BE(2); o = 4 } else if (n === 127) { if (buf.length < 10) break; n = Number(buf.readBigUInt64BE(2)); o = 10 }
        if (buf.length < o + n) break
        const op = buf[0] & 15, m = buf.subarray(o, o + n); buf = buf.subarray(o + n)
        if (op === 9) { s.write(Buffer.concat([Buffer.from([0x8a, 0x80 | m.length, 0, 0, 0, 0]), m])); continue }
        if (op === 1) { const x = /@(\d{13})@/.exec(m.toString('utf8')); if (x) { got++; lat.push(Date.now() - x[1]) } }
      }
    })
    s.on('error', () => { if (!up) { bad++; ok() } }); s.on('close', () => { if (up) closed++ })
  })
  const mine = []; for (let g = 1; g <= TEAMS; g++) if (g % W === part) for (let k = 1; k <= 20; k++) mine.push([g, k])
  let i = 0; await Promise.all(Array.from({ length: 24 }, async () => { while (i < mine.length) await connect(...mine[i++]) }))
  await sleep(1500); process.send({ t: 'ready', open, bad })
  process.on('message', async () => {
    const agent = new http.Agent({ keepAlive: true }), end = Date.now() + SEC * 1000; let n = 0; const t0 = Date.now()
    const wr = () => { const g = R(TEAMS), u = (g - 1) * 20 + R(20), data = JSON.stringify({ workspace_id: md5('t' + g), ops: [{ op: 'page.props', id: md5(`r${g}-${R(+(process.argv[6] ?? 5000))}`), set: { memo: `@${Date.now()}@` } }] })
      const r = http.request({ agent, port: ports[R(ports.length) - 1], method: 'POST', path: '/api/tx', headers: { cookie: 'gotion_session=tok' + u, 'x-gotion': '1', 'content-type': 'application/json', 'content-length': Buffer.byteLength(data) } }, (s) => { s.resume(); s.statusCode === 200 ? sent++ : werr++ }); r.on('error', () => werr++); r.end(data) }
    while (Date.now() < end) { while (n < (Date.now() - t0) / 1000 * RATE / W) { wr(); n++ } await sleep(5) }
    await sleep(4000); process.send({ t: 'end', got, sent, werr, lat, closed }, () => process.exit())
  })
}
