/** 表单题目的条件显示。规则与后端 databases.py 的 _visible 保持一致。 */
export interface When { id: string; any?: string[] }
interface Asked { id: string; when?: When | null }

const answered = (v: unknown) => !(v === undefined || v === null || v === '' || v === false || (Array.isArray(v) && !v.length))
/** 依赖的题目自己也被隐藏时，后面的跟着隐藏；依赖的题目已被移除则忽略条件 */
export function visible<T extends Asked>(qs: T[], vals: Record<string, any>): T[] {
  const all = new Set(qs.map((q) => q.id)), hidden = new Set<string>()
  return qs.filter((q) => {
    const w = q.when
    if (!w || !all.has(w.id)) return true
    const v = vals[w.id], hit = !hidden.has(w.id) && (w.any?.length ? [v].flat().some((x) => w.any!.includes(x)) : answered(v))
    if (!hit) hidden.add(q.id)
    return hit
  })
}
