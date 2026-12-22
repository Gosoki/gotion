/** 按滚动位置只渲染看得见的部分；支持不等高（换行的行会被实测）。 */
import { computed, onBeforeUnmount, onMounted, shallowRef, triggerRef, watch, type Ref } from 'vue'

export function useVirtual(o: { count: () => number; key: (i: number) => string; size: (i: number) => number; el: Ref<HTMLElement | null>; scroller: () => HTMLElement | null | undefined; overscan?: number }) {
  const measured = new Map<string, number>(), bump = shallowRef(0)
  const offsets = computed(() => {
    void bump.value
    const n = o.count(), a = new Float64Array(n + 1)
    for (let i = 0; i < n; i++) a[i + 1] = a[i]! + (measured.get(o.key(i)) ?? o.size(i))
    return a
  })
  const range = shallowRef<[number, number]>([0, 0])
  const find = (y: number) => { const a = offsets.value; let lo = 0, hi = a.length - 1; while (lo < hi) { const m = (lo + hi) >> 1; if (a[m + 1]! <= y) lo = m + 1; else hi = m } return lo }
  function update() {
    const s = o.scroller(), e = o.el.value, n = o.count()
    if (!s || !e) return
    const sr = s.getBoundingClientRect(), top = sr.top - e.getBoundingClientRect().top, pad = o.overscan ?? 500
    const lo = Math.max(0, find(top - pad)), hi = Math.min(n, find(top + (sr.height || 900) + pad) + 1)
    if (lo !== range.value[0] || hi !== range.value[1]) range.value = [lo, hi]
  }
  let raf = 0
  const later = () => { if (!raf) raf = requestAnimationFrame(() => { raf = 0; update() }) }
  let bound: HTMLElement | null = null
  const ro = new ResizeObserver(later)
  onMounted(() => { bound = o.scroller() ?? null; bound?.addEventListener('scroll', update, { passive: true }); if (bound) ro.observe(bound); if (o.el.value) ro.observe(o.el.value); update() })
  onBeforeUnmount(() => { bound?.removeEventListener('scroll', update); ro.disconnect(); mo.disconnect(); cancelAnimationFrame(raf) })
  watch(() => [o.count(), offsets.value], later, { flush: 'post' })
  // 实测高度
  const els = new WeakMap<Element, string>()
  const mo = new ResizeObserver((list) => {
    let hit = false
    for (const x of list) { const k = els.get(x.target), h = (x.target as HTMLElement).offsetHeight; if (k && h && measured.get(k) !== h) { measured.set(k, h); hit = true } }
    if (hit) { bump.value++; triggerRef(bump) }
  })
  const measure = (el: Element | null, key: string) => { if (el && els.get(el) !== key) { els.set(el, key); mo.observe(el) } }
  const forget = () => { measured.clear(); bump.value++ }
  /** 让第 i 项进入视野（考虑顶部粘性表头） */
  function reveal(i: number, head = 40, foot = 60) {
    const s = o.scroller(), e = o.el.value
    if (!s || !e) return
    const sr = s.getBoundingClientRect(), base = e.getBoundingClientRect().top - sr.top, y0 = base + offsets.value[i]!, y1 = base + offsets.value[i + 1]!
    if (y0 < head) s.scrollTop += y0 - head
    else if (y1 > sr.height - foot) s.scrollTop += y1 - sr.height + foot
  }
  return { range, offsets, update, measure, forget, reveal, total: computed(() => offsets.value[offsets.value.length - 1]!) }
}
