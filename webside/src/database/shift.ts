/** 时间线的依赖顺延：前面的条目挪了，依赖它的条目跟着往后排。只算日期，不碰数据。 */
import { addDays, diffDays } from '@/lib/dates'

export interface Bar { start: Date; end: Date }
/** overlap：撞上了才往后挪；gap：前后间隔保持不变，往前挪也跟着；off：不动 */
export type Mode = 'overlap' | 'gap' | 'off'

const off = (d: Date) => d.getDay() % 6 === 0
/** 开始日避开周末，工作日的天数不变 */
function weekdays(b: Bar, start: Date): Bar {
  let left = 0
  for (let d = b.start; d <= b.end; d = addDays(d, 1)) if (!off(d)) left++
  while (off(start)) start = addDays(start, 1)
  let end = start
  for (left = Math.max(left, 1) - 1; left > 0;) { end = addDays(end, 1); if (!off(end)) left-- }
  return { start, end }
}
/**
 * id 挪到 to 之后，哪些条目要跟着挪、挪到哪天。next：条目 → 直接依赖它的条目。
 * 成环时忽略绕回来的那条线，每个条目最多挪一次。
 */
export function follow(id: string, to: Bar, spans: Map<string, Bar>, next: Map<string, string[]>, mode: Mode, skipWeekend = false): Map<string, Bar> {
  const out = new Map([[id, to]]), was = spans.get(id)
  if (mode === 'off' || !was || !diffDays(was.end, to.end)) return out
  // 排出先后：前置都算完才轮到自己。用栈代替递归，依赖链多长都不会溢出
  const order: string[] = [], seen = new Set([id]), stack = [{ id, i: 0 }]
  while (stack.length) {
    const top = stack.at(-1)!, n = next.get(top.id)?.[top.i++]
    if (n === undefined) { order.push(top.id); stack.pop() } else if (!seen.has(n) && spans.has(n)) { seen.add(n); stack.push({ id: n, i: 0 }) }
  }
  order.reverse()
  const at = new Map(order.map((x, i) => [x, i])), prev = new Map<string, string[]>()
  for (const [a, l] of next) for (const b of l) if (at.has(b) && spans.has(a) && (at.get(a) ?? -1) < at.get(b)!) { const l2 = prev.get(b); if (l2) l2.push(a); else prev.set(b, [a]) }
  for (const x of order.slice(1)) {
    const b = spans.get(x)!
    let n = -Infinity
    for (const a of prev.get(x)!) {
      const old = spans.get(a)!, now = out.get(a)
      // 没挪动的前置只负责挡着：往前挪不能越过它
      if (!now) { if (mode === 'gap') n = Math.max(n, Math.min(0, diffDays(b.start, old.end) + 1)); continue }
      n = Math.max(n, mode === 'gap' ? diffDays(old.end, now.end) : diffDays(old.end, now.end) > 0 ? Math.max(0, diffDays(b.start, now.end) + 1) : 0)
    }
    if (!n || n === -Infinity) continue
    out.set(x, skipWeekend ? weekdays(b, addDays(b.start, n)) : { start: addDays(b.start, n), end: addDays(b.end, n) })
  }
  return out
}
