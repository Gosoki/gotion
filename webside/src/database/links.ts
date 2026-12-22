/** 自由链接：任何一格都能链到任何表的任何一条、任何页面。文本里存 [[id]]，显示和编辑时换成对方当前的标题。 */
import { computed, reactive, ref, shallowRef, watch, type Ref } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { newId } from '@/lib/ids'
import { debounce, fuzzy } from '@/lib/util'
import { rec, ws } from '@/store/records'
import { commit } from '@/store/tx'
import { can, page, pageTitle } from '@/store/workspace'
import type { Page } from '@/types'

export const TOKEN = /\[\[([0-9a-f]{32})\]\]/g
const nameOf = (id: string) => { const p = page(id); return p === undefined ? '…' : p === null ? t('看不到的页面') : pageTitle(p) }
export const hasLink = (s: string) => s.includes('[[')
/** 给筛选、排序、公式、复制用的纯文字 */
export const plain = (s: string) => (hasLink(s) ? s.replace(TOKEN, (_, id: string) => nameOf(id)) : s)

/** 编辑中的一格文本：记号显示成 [[标题]]，保存时换回 id。手打的 [[标题]] 只要对得上唯一的标题也会变成链接。 */
export class Draft {
  private ids = new Map<string, string>()
  open(s: string): string { this.ids.clear(); return s.replace(TOKEN, (_, id: string) => `[[${this.label(id, nameOf(id))}]]`) }
  /** 同一格里两个对象重名时加序号区分 */
  label(id: string, title: string): string {
    const base = title.replace(/[[\]\n]/g, ' ').trim() || t('无标题')
    for (let i = 1; ; i++) { const l = i > 1 ? `${base} ·${i}` : base; if (!this.ids.has(l) || this.ids.get(l) === id) { this.ids.set(l, id); return l } }
  }
  close(s: string): string {
    if (!hasLink(s)) return s
    return s.replace(/\[\[([^[\]\n]+)\]\]/g, (all, l: string) => { const id = this.ids.get(l) ?? byTitle(l.trim()); return id ? `[[${id}]]` : all })
  }
}
function byTitle(s: string): string | undefined {
  if (/^[0-9a-f]{32}$/.test(s)) return s
  const k = s.toLowerCase(), hit = [...rec.values()].filter((r) => !r.trashed_at && !r.is_template && r.title.trim().toLowerCase() === k)
  return hit.length === 1 ? hit[0]!.id : undefined
}

export interface Hit { id: string; title: string; icon?: string | null; kind: Page['kind']; from: string }
const fromOf = (r: { db_id?: string | null; parent_id?: string | null }) => { const up = rec.get(r.db_id ?? r.parent_id ?? ''); return up ? pageTitle(up) : '' }
/** 边输边搜：本地已有的立刻出结果，没加载过的表由服务器补上。 */
export function useLinkSearch(q: Ref<string>, o: { self?: () => string | undefined; exclude?: () => string[] }) {
  const remote = shallowRef<{ q: string; list: Hit[] }>({ q: '', list: [] }), busy = ref(false)
  const find = debounce(async (s: string) => {
    try {
      const r = await get(`/workspaces/${ws.info!.id}/search?title_only=true&limit=20&q=${encodeURIComponent(s)}`)
      if (q.value.trim() === s) remote.value = { q: s, list: r.results.map((x: any) => ({ id: x.id, title: pageTitle(x), icon: x.icon, kind: x.kind, from: x.path?.at(-1)?.title ?? '' })) }
    } catch { /* 离线时只用本地结果 */ }
    if (q.value.trim() === s) busy.value = false
  }, 160)
  watch(q, (v) => { const s = v.trim(); busy.value = !!s; if (s) find(s) })
  const list = computed<Hit[]>(() => {
    const s = q.value.trim(), no = new Set([o.self?.(), ...(o.exclude?.() ?? [])])
    const local = [...rec.values()].filter((r) => !r.trashed_at && !r.is_template && !no.has(r.id) && (s || r.title)).map((r) => ({ r, s: s ? fuzzy(s, pageTitle(r)) : r.updated_at / 1e15 })).filter((x) => x.s >= 0).sort((a, b) => b.s - a.s || b.r.updated_at - a.r.updated_at).slice(0, 40)
    const seen = new Set(local.map((x) => x.r.id))
    return [...local.map(({ r }) => ({ id: r.id, title: pageTitle(r), icon: r.icon, kind: r.kind, from: fromOf(r) })), ...(remote.value.q === s ? remote.value.list.filter((x) => !seen.has(x.id) && !no.has(x.id)) : [])]
  })
  return { list, busy }
}

/** 记住「从这张表链出去时，上次新建在哪张表」 */
const lastTarget = reactive<Record<string, string>>((() => { try { return JSON.parse(localStorage.getItem('gotion:link-target') ?? '{}') } catch { return {} } })())
/** 没有就当场新建：候选是上次用过的表、这一列已经链接到的表、当前表；最后一项是独立页面。 */
export function newTargets(dbId: string | undefined, linked: string[] = []): { id: string; label: string }[] {
  const ids = [...new Set([lastTarget[dbId ?? ''], ...linked.map((i) => rec.get(i)?.db_id), dbId])].filter((x): x is string => !!x && !!rec.get(x) && !rec.get(x)!.trashed_at && can(x, 'content')).slice(0, 3)
  return ids.map((id) => ({ id, label: pageTitle(rec.get(id)) }))
}
export function createLinked(title: string, target: { db?: string; under?: string }, source?: string): string {
  const id = newId()
  if (target.db && source) { lastTarget[source] = target.db; localStorage.setItem('gotion:link-target', JSON.stringify(lastTarget)) }
  void commit({ op: 'page.create', id, title, ...(target.db ? { db_id: target.db } : { parent_id: target.under }) }, { label: t('新建并链接') })
  return id
}
