/** 一个数据库视图的全部状态：当前视图、可见属性、行、分组、新建与打开。各布局组件共用。 */
import { computed, inject, reactive, ref, shallowRef, watch, type ComputedRef, type InjectionKey, type Ref } from 'vue'
import { useRouter } from 'vue-router'
import { t } from '@/lib/i18n'
import { newId, posBetween, shortId } from '@/lib/ids'
import { clickMode, openPage, peekOrder, type OpenMode } from '@/store/nav'
import { dbState, dbViews, liveProps, rec, type DbState } from '@/store/records'
import { asRow, mergedProps, sourcesOf, spotOp, spots } from '@/store/sources'
import { commit } from '@/store/tx'
import { can, defaultOptions, viewLabel } from '@/store/workspace'
import type { FilterGroup, FilterRule, Op, Page, Prop, PropType, View, ViewConfig, ViewType } from '@/types'
import { defaultsFrom, groupRows, hasActive, isGroup, matches, sortRows, viewRows, type Group } from './engine'
import { withSubs } from './tree'

export interface NewProp { name?: string; config?: any; after?: string; before?: string; show?: boolean }
export interface NewRow { values?: Record<string, any>; title?: string; group?: Group; subgroup?: Group; after?: Page; before?: Page; top?: boolean; template?: string | null; open?: boolean | OpenMode; parent?: string; /** 放进合并的哪张表 */ into?: string }
export interface DbCtx {
  id: string; host: string | null; full: boolean; d: DbState; tile?: Tile | null
  page: ComputedRef<Page | undefined>
  views: ComputedRef<View[]>; view: ComputedRef<View | undefined>; config: ComputedRef<ViewConfig>; type: ComputedRef<ViewType>
  /** 能改结构（属性、视图） / 能改内容（行） */
  structural: ComputedRef<boolean>; writable: ComputedRef<boolean>
  props: ComputedRef<Prop[]>; shown: ComputedRef<Prop[]>; title: ComputedRef<Prop | undefined>
  rows: ComputedRef<Page[]>; groups: ComputedRef<Group[] | null>; total: ComputedRef<number>
  quick: Ref<string>; editingRow: Ref<string>
  select(id: string): void
  set(patch: Partial<ViewConfig>, label?: string): void
  isLocal: ComputedRef<boolean>; resetLocal(): void
  /** 新条目默认放进哪张表（合集可以指定） */
  home: ComputedRef<string>
  create(o?: NewRow): string
  open(id: string, e?: MouseEvent | KeyboardEvent, mode?: OpenMode): void
  toggleProp(id: string, on?: boolean): void
  isShown(id: string): boolean
  /** 条件配色的结果：整行的颜色、单个单元格的颜色 */
  tint(row: Page): { row?: string; cells: Record<string, string> } | undefined
  addProp(type: PropType, o?: NewProp): string
  addView(type: ViewType): string
}
export const DB: InjectionKey<DbCtx> = Symbol('db')
export const useDb = () => inject(DB)!
/** 放在仪表盘里时：内容区的高度，以及仪表盘的共同筛选折算到这张表上的规则 */
export interface Tile { height: Ref<number>; rules: (d: DbState) => FilterRule[] }
export const TILE: InjectionKey<Tile> = Symbol('tile')

/** 表格默认显示全部属性，其余布局默认只显示标题，由用户挑 */
const showsAll = (v: ViewType) => v === 'table'

export const defaultConfig = (type: ViewType, props: Prop[]): ViewConfig => {
  const st = props.find((p) => p.type === 'status') ?? props.find((p) => p.type === 'select'), dt = props.find((p) => p.type === 'date'), pl = props.find((p) => p.type === 'place')
  const shown = props.filter((p) => ['status', 'select', 'multi_select', 'person', 'date'].includes(p.type)).slice(0, 4).map((p) => p.id)
  switch (type) {
    case 'board': return { ...(st ? { group: { prop: st.id } } : {}), shown: shown.filter((x) => x !== st?.id) }
    case 'calendar': case 'timeline': return { ...(dt ? { date: dt.id } : {}), shown: shown.filter((x) => x !== dt?.id).slice(0, 2) }
    case 'chart': return { chart: { type: 'bar', x: st?.id ?? 'title', y: 'count' } }
    case 'map': return { ...(pl ? { place: pl.id } : {}), shown: shown.slice(0, 3) }
    case 'list': case 'gallery': case 'feed': return { shown }
    default: return {}
  }
}

export function createDb(o: { id: string; host?: string | null; full?: boolean; editable: () => boolean; openMode: () => OpenMode; tile?: Tile | null }): DbCtx {
  const real = dbState(o.id), merged = computed(() => mergedProps(real))
  // 合并了别的表时，选项里要补上它们才有的；其余照旧
  const d: DbState = { id: real.id, views: real.views, rows: real.rows, state: real.state, get props() { return merged.value } }
  const router = useRouter(), host = o.host ?? null
  const page = computed(() => rec.get(o.id))
  // 引用块还没有自己的视图时，先借用原数据库的
  const views = computed(() => { const own = dbViews(d, host); return own.length || !host ? own : dbViews(d, null) })
  const memo = `gotion:view:${host ?? o.id}`, picked = ref(o.full ? '' : (localStorage.getItem(memo) ?? ''))
  const view = computed(() => { const want = o.full ? (router.currentRoute.value.query.peek === o.id ? picked.value : String(router.currentRoute.value.query.v ?? picked.value)) : picked.value; return views.value.find((v) => v.id === want) ?? views.value[0] })
  const structural = computed(() => o.editable() && can(o.id, 'edit') && !page.value?.settings?.locked)
  const writable = computed(() => o.editable() && can(o.id, 'content'))
  const local = reactive<Record<string, Partial<ViewConfig>>>({})
  const config = computed<ViewConfig>(() => ({ ...view.value?.config, ...(view.value ? local[view.value.id] : {}) }))
  const type = computed<ViewType>(() => view.value?.type ?? 'table')
  const quick = ref(''), editingRow = ref('')

  const props = computed(() => liveProps(d)), title = computed(() => props.value.find((p) => p.type === 'title'))
  const ordered = computed(() => {
    const ord = config.value.order
    if (!ord?.length) return props.value
    const by = new Map(props.value.map((p) => [p.id, p])), out = ord.map((i) => by.get(i)).filter((p): p is Prop => !!p), have = new Set(out.map((p) => p.id))
    // 视图保存顺序之后才新增的属性：插到它原本的前一个属性后面
    props.value.forEach((p, i) => { if (have.has(p.id)) return; const prev = props.value.slice(0, i).reverse().find((x) => have.has(x.id)); out.splice(prev ? out.indexOf(prev) + 1 : out.length, 0, p); have.add(p.id) })
    return out
  })
  const isShown = (id: string) => { const p = d.props.get(id); if (!p) return false; if (p.type === 'title') return true; return showsAll(type.value) ? !config.value.hidden?.includes(id) : !!config.value.shown?.includes(id) }
  const shown = computed(() => { const c = config.value; const vis = showsAll(type.value) ? new Set(ordered.value.filter((p) => p.type === 'title' || !c.hidden?.includes(p.id)).map((p) => p.id)) : new Set(['title', ...(c.shown ?? [])]); return ordered.value.filter((p) => vis.has(p.id) || p.type === 'title') })

  // 刚新建的行即使暂时不满足筛选也留在眼前，换视图或改筛选后恢复正常
  const keep = shallowRef(new Set<string>())
  watch(() => [view.value?.id, config.value.filter, quick.value], () => { if (keep.value.size) keep.value = new Set() })
  const rows = computed(() => {
    const c = config.value, more = o.tile?.rules(d) ?? []
    const full = more.length ? { ...c, filter: { and: [...(c.filter ? [c.filter] : []), ...more] } } : c, up = page.value?.settings?.subitems?.parent
    const base = c.sub_show === 'parents' && up && !d.props.get(up)?.deleted_at ? withSubs(viewRows(d, full, quick.value), viewRows(d, { ...c, filter: undefined }), up) : viewRows(d, full, quick.value)
    if (!keep.value.size) return base
    const have = new Set(base.map((r) => r.id)), extra = [...keep.value].map((i) => rec.get(i)).filter((r): r is Page => !!r && !r.trashed_at && !have.has(r.id)).map((r) => asRow(r, o.id)).filter((r) => r.db_id === o.id)
    return extra.length ? sortRows([...base, ...extra], config.value.sorts, d.props) : base
  })
  const total = computed(() => rows.value.length)
  const groups = computed(() => {
    const g = config.value.group, p = g && d.props.get(g.prop)
    if (!p || p.deleted_at) return null
    return groupRows(rows.value, p, g).filter((x) => !g.hidden?.includes(x.key))
  })

  function set(patch: Partial<ViewConfig>, label = t('调整视图')) {
    const v = view.value
    if (!v) return
    if (!structural.value) { local[v.id] = { ...local[v.id], ...patch }; return }
    void commit({ op: 'view.update', id: v.id, set: { config: Object.fromEntries(Object.entries(patch).map(([k, x]) => [k, x === undefined ? null : x])) } }, { label })
  }
  const isLocal = computed(() => !!view.value && !!Object.keys(local[view.value.id] ?? {}).length)
  const resetLocal = () => { if (view.value) delete local[view.value.id] }
  function select(id: string) {
    picked.value = id
    if (o.full && router.currentRoute.value.query.peek !== o.id) void router.replace({ query: { ...router.currentRoute.value.query, v: id } })
    else localStorage.setItem(memo, id)
  }
  function groupValues(g?: Group): Record<string, any> {
    if (!g || g.value === undefined) return {}
    return { [g.prop.id]: g.value }
  }
  /** 新条目默认放进哪张表 */
  const home = computed(() => { const x = page.value?.settings?.new_in; return x && x !== o.id && sourcesOf(o.id).some((s) => s.db === x) && can(x, 'content') ? x : o.id })
  function create(n: NewRow = {}): string {
    const want = n.parent ? o.id : n.into ?? (n.template ? rec.get(n.template)?.db_id : undefined) ?? home.value, into = want !== o.id && sourcesOf(o.id).some((s) => s.db === want) && can(want, 'content') ? want : o.id
    const id = newId(), all = [...dbState(into).rows].map((x) => rec.get(x)).filter((x): x is Page => !!x)
    let position = '', spot = ''  // spot：在合集里的位置
    if (n.after) { const next = rows.value[rows.value.findIndex((r) => r.id === n.after!.id) + 1]; spot = spots(1, n.after.position, next && next.position > n.after.position ? next.position : null)[0]! } else if (n.before) { const prev = rows.value[rows.value.findIndex((r) => r.id === n.before!.id) - 1]; spot = spots(1, prev && prev.position < n.before.position ? prev.position : null, n.before.position)[0]! }
    if (spot && into === o.id && spot[0] !== '~') { position = spot; spot = '' } else if (n.top) position = posBetween(null, all.reduce<string | null>((m, r) => (m === null || r.position < m ? r.position : m), null))
    else position = posBetween(all.reduce<string | null>((m, r) => (m === null || r.position > m ? r.position : m), null), null)
    const more = o.tile?.rules(d)
    const vals: Record<string, any> = { ...(more?.length ? defaultsFrom({ and: more }, d.props) : {}), ...defaultsFrom(config.value.filter, d.props), ...groupValues(n.group), ...groupValues(n.subgroup), ...n.values }
    const sub = page.value?.settings?.subitems
    if (n.parent && sub) vals[sub.parent] = [n.parent]
    for (const k of Object.keys(vals)) if (vals[k] === null || vals[k] === undefined || d.props.get(k)?.type === 'title') delete vals[k]
    const tpl = n.template === null ? undefined : (n.template ?? rec.get(into)?.settings?.default_template)
    keep.value = new Set([...keep.value, id])
    void commit([{ op: 'page.create', id, db_id: into, ...(into !== o.id ? { via: o.id } : {}), title: n.title ?? '', position, ...(Object.keys(vals).length ? { props: vals } : {}), ...(tpl && rec.get(tpl) ? { template_id: tpl } : {}) }, ...(spot && can(o.id, 'edit') ? [spotOp(o.id, id, spot)] : [])], { label: t('新建行') })
    if (n.open) open(id, undefined, n.open === true ? undefined : n.open)
    return id
  }
  function open(id: string, e?: MouseEvent | KeyboardEvent, mode?: OpenMode) {
    const outer = o.openMode()
    const base: OpenMode = mode ?? (outer !== 'full' ? outer : (config.value.open_in ?? page.value?.settings?.open_in ?? (['gallery', 'board'].includes(type.value) ? 'center' : 'side')))
    const seen = new Set<string>()
    peekOrder.value = (groups.value ? groups.value.flatMap((g) => g.rows) : rows.value).map((r) => r.id).filter((x) => !seen.has(x) && seen.add(x))
    openPage(id, e ? clickMode(e as MouseEvent, base) : base)
  }
  function toggleProp(id: string, on = !isShown(id)) {
    const c = config.value
    if (showsAll(type.value)) set({ hidden: on ? (c.hidden ?? []).filter((x) => x !== id) : [...(c.hidden ?? []), id] }, t('显示或隐藏属性'))
    else set({ shown: on ? [...(c.shown ?? []), id] : (c.shown ?? []).filter((x) => x !== id) }, t('显示或隐藏属性'))
  }
  function addProp(pt: PropType, x: NewProp = {}): string {
    const id = shortId(), list = props.value, at = x.after ? list.findIndex((p) => p.id === x.after) : x.before ? list.findIndex((p) => p.id === x.before) - 1 : list.length - 1
    const cfg = x.config ?? (pt === 'status' ? { options: defaultOptions.status() } : pt === 'select' || pt === 'multi_select' ? { options: [] } : {})
    const ops: Op[] = [{ op: 'prop.create', database_id: o.id, id, name: x.name || uniqueName(propLabel(pt)), type: pt, config: cfg, position: posBetween(list[at]?.position, list[at + 1]?.position) }]
    const v = view.value, c = config.value
    if (v && structural.value) {
      const patch: Record<string, any> = {}
      if (c.order?.length && (x.after || x.before)) { const l = [...ordered.value.map((p) => p.id)]; const i = l.indexOf((x.after ?? x.before)!); l.splice(x.after ? i + 1 : i, 0, id); patch.order = l }
      if (!showsAll(v.type) && x.show !== false) patch.shown = [...(c.shown ?? []), id]
      if (Object.keys(patch).length) ops.push({ op: 'view.update', id: v.id, set: { config: patch } })
    }
    void commit(ops, { label: t('新建属性') })
    return id
  }
  const uniqueName = (n: string) => { const have = new Set(props.value.map((p) => p.name)); if (!have.has(n)) return n; for (let i = 1; ; i++) if (!have.has(`${n} ${i}`)) return `${n} ${i}` }
  function addView(vt: ViewType): string {
    const id = newId(), ops: Op[] = []
    let cfg = defaultConfig(vt, props.value)
    // 日历 / 时间线必须有日期，看板必须有分组，地图必须有地点：没有就顺手建好，不让用户面对空白
    if ((vt === 'calendar' || vt === 'timeline') && !cfg.date) { const pid = shortId(); ops.push({ op: 'prop.create', database_id: o.id, id: pid, name: uniqueName(t('日期')), type: 'date', config: {}, position: posBetween(props.value.at(-1)?.position, null) }); cfg = { ...cfg, date: pid } }
    if (vt === 'board' && !cfg.group) { const pid = shortId(); ops.push({ op: 'prop.create', database_id: o.id, id: pid, name: uniqueName(t('状态')), type: 'status', config: { options: defaultOptions.status() }, position: posBetween(props.value.at(-1)?.position, null) }); cfg = { ...cfg, group: { prop: pid } } }
    if (vt === 'map' && !cfg.place) { const pid = shortId(); ops.push({ op: 'prop.create', database_id: o.id, id: pid, name: uniqueName(t('地点')), type: 'place', config: {}, position: posBetween(props.value.at(-1)?.position, null) }); cfg = { ...cfg, place: pid } }
    ops.push({ op: 'view.create', id, database_id: o.id, host_id: host, name: viewLabel(vt), type: vt, config: cfg, position: posBetween(views.value.at(-1)?.position, null) })
    void commit(ops, { label: t('新建视图') })
    select(id)
    return id
  }
  const colorRules = computed(() => (config.value.colors ?? []).filter((x) => hasActive(x.filter)))
  /** 从上到下，先命中的规则优先 */
  function tint(row: Page) {
    let out: ReturnType<DbCtx['tint']>
    for (const x of colorRules.value) {
      if (!matches(row, x.filter, d.props)) continue
      out ??= { cells: {} }
      if (x.on === 'row') out.row ??= x.color
      else out.cells[x.on] ??= x.color
    }
    return out
  }
  return { id: o.id, host, full: !!o.full, d, tile: o.tile, page, views, view, config, type, structural, writable, props, shown, title, rows, groups, total, quick, editingRow, select, set, isLocal, resetLocal, create, home, open, toggleProp, isShown, addProp, addView, tint }
}

export const propLabel = (x: PropType): string => ({
  title: t('标题'), text: t('文本'), number: t('数字'), select: t('单选'), multi_select: t('多选'), status: t('状态'), date: t('日期'), person: t('人员'), files: t('文件和媒体'), checkbox: t('复选框'), url: t('网址'), email: t('邮箱'), phone: t('电话'), place: t('地点'),
  relation: t('关联'), rollup: t('汇总'), formula: t('公式'), page_ref: t('自由链接'), backlinks: t('反向链接'), unique_id: t('编号'), button: t('按钮'), created_time: t('创建时间'), created_by: t('创建者'), updated_time: t('最后编辑时间'), updated_by: t('最后编辑者'),
} as Record<PropType, string>)[x]
export const ADDABLE: PropType[] = ['text', 'page_ref', 'backlinks', 'number', 'select', 'multi_select', 'status', 'date', 'person', 'files', 'checkbox', 'url', 'email', 'phone', 'place', 'formula', 'relation', 'rollup', 'button', 'unique_id', 'created_time', 'created_by', 'updated_time', 'updated_by']

/** 筛选树的不可变更新 */
export function mapFilter(f: FilterGroup, fn: (r: FilterRule) => FilterRule | null): FilterGroup {
  const k = f.or ? 'or' : 'and'
  return { ...f, [k]: (f[k] ?? []).map((n) => (isGroup(n) ? mapFilter(n, fn) : fn(n))).filter(Boolean) }
}
