/** 撒一把彩带，一秒多自己消失。系统设置了「减少动态效果」时不撒。 */
export function confetti() {
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return
  const c = document.createElement('canvas'), g = c.getContext('2d')!, W = innerWidth, H = innerHeight, k = devicePixelRatio || 1, css = getComputedStyle(document.documentElement)
  Object.assign(c.style, { position: 'fixed', inset: '0', width: '100%', height: '100%', pointerEvents: 'none', zIndex: '200' })
  c.className = 'confetti'; c.width = W * k; c.height = H * k; g.scale(k, k)
  const colors = ['red', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink'].map((x) => css.getPropertyValue(`--c-${x}`).trim())
  const bits = Array.from({ length: 140 }, (_, i) => { const left = i % 2, a = (left ? -60 : -120) * Math.PI / 180 + (Math.random() - 0.5) * 0.9, v = 9 + Math.random() * 11; return { x: left ? 0 : W, y: H * 0.75, vx: Math.cos(a) * v * W / 1100, vy: Math.sin(a) * v * H / 720, r: Math.random() * 6, s: 5 + Math.random() * 5, c: colors[i % colors.length]! } })
  document.body.append(c)
  const t0 = performance.now()
  let last = t0
  const frame = (now: number) => {
    const age = now - t0, d = Math.min(3, (now - last) / 16.7)
    last = now
    if (age > 1800) { c.remove(); return }
    g.clearRect(0, 0, W, H); g.globalAlpha = Math.min(1, (1800 - age) / 500)
    for (const b of bits) { b.x += b.vx * d; b.y += b.vy * d; b.vy += 0.38 * d; b.vx *= 0.985 ** d; b.r += 0.15 * d; g.save(); g.translate(b.x, b.y); g.rotate(b.r); g.scale(1, Math.cos(b.r * 2)); g.fillStyle = b.c; g.fillRect(-b.s / 2, -b.s / 4, b.s, b.s / 2); g.restore() }
    requestAnimationFrame(frame)
  }
  requestAnimationFrame(frame)
}
