/** 触屏上滑动是滚动，按住不动一会儿才算拖；鼠标和触控笔立刻开始。start 里自己监听 pointermove / pointerup。 */
export function holdToDrag(e: PointerEvent, start: () => void) {
  if (e.pointerType !== 'touch') { start(); return }
  const el = e.target as HTMLElement
  let on = false
  // 要在手指落下时就注册好：滚动一旦开始就拦不住了
  const block = (x: TouchEvent) => { if (on) x.preventDefault() }
  const near = (m: PointerEvent) => { if (!on && Math.hypot(m.clientX - e.clientX, m.clientY - e.clientY) > 8) end() }
  const end = () => { clearTimeout(timer); el.removeEventListener('touchmove', block); removeEventListener('pointermove', near); removeEventListener('pointerup', end); removeEventListener('pointercancel', end) }
  const timer = setTimeout(() => { on = true; navigator.vibrate?.(12); start() }, 320)
  el.addEventListener('touchmove', block, { passive: false })
  addEventListener('pointermove', near)
  addEventListener('pointerup', end)
  addEventListener('pointercancel', end)
}
