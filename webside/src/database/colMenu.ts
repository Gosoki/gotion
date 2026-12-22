/** 列头菜单。 */
import { ArrowDown, ArrowLeftToLine, ArrowRightToLine, ArrowUp, Copy, EyeOff, Group as GroupIcon, ListFilter, Pin, PinOff, Repeat, Settings2, Sigma, Sparkles, Trash2, WrapText } from '@lucide/vue'
import { t } from '@/lib/i18n'
import { posBetween, shortId } from '@/lib/ids'
import { session } from '@/store/session'
import { commit } from '@/store/tx'
import { toast, type MenuItem } from '@/store/ui'
import type { Prop, PropType } from '@/types'
import { ADDABLE, propLabel, type DbCtx } from './ctx'
import { calcLabel, calcOptions, GROUPABLE } from './engine'
import { PROP_ICONS } from './icons'

export const calcMenu = (db: DbCtx, p: Prop): MenuItem[] => [{ label: t('不计算'), checked: !db.config.value.calc?.[p.id], run: () => { const { [p.id]: _, ...r } = db.config.value.calc ?? {}; db.set({ calc: r }) } }, { divider: true }, ...calcOptions(p).map((f): MenuItem => ({ label: calcLabel(f), checked: db.config.value.calc?.[p.id] === f, run: () => db.set({ calc: { ...db.config.value.calc, [p.id]: f } }) }))]

const AI_FILL = new Set<PropType>(['text', 'number', 'select', 'multi_select', 'status', 'date', 'checkbox', 'url', 'email', 'phone'])
export function columnMenu(db: DbCtx, p: Prop, index: number, o: { edit: () => void; filter: () => void; fill: () => void }): MenuItem[] {
  const c = db.config.value, s = db.structural.value, sort = c.sorts?.find((x) => x.prop === p.id), isTitle = p.type === 'title', frozen = (c.freeze ?? 1) === index + 1
  const setSort = (dir: 'asc' | 'desc') => db.set({ sorts: sort?.dir === dir ? c.sorts!.filter((x) => x.prop !== p.id) : [...(c.sorts ?? []).filter((x) => x.prop !== p.id), { prop: p.id, dir }] }, t('调整排序'))
  const insert = (side: 'before' | 'after'): MenuItem[] => ADDABLE.map((x: PropType) => ({ icon: PROP_ICONS[x], label: propLabel(x), run: () => { db.addProp(x, { [side]: p.id }) } }))
  function convert(x: PropType) { if (x !== p.type) void commit({ op: 'prop.convert', database_id: db.id, id: p.id, type: x, config: {} }, { label: t('更改属性类型') }) }
  return [
    ...(s ? [{ icon: Settings2, label: t('编辑属性'), run: o.edit }] : []),
    ...(s && !isTitle ? [{ icon: Repeat, label: t('更改类型'), children: ADDABLE.map((x): MenuItem => ({ icon: PROP_ICONS[x], label: propLabel(x), checked: x === p.type, run: () => (['relation', 'rollup', 'formula', 'button'].includes(x) ? o.edit() : convert(x)) })) }] : []),
    ...(s ? [{ divider: true }] : []),
    ...(p.type === 'button' ? [] : [
      { icon: ArrowUp, label: t('升序'), checked: sort?.dir === 'asc', run: () => setSort('asc') }, { icon: ArrowDown, label: t('降序'), checked: sort?.dir === 'desc', run: () => setSort('desc') },
      { icon: ListFilter, label: t('筛选'), run: o.filter },
      ...(GROUPABLE.includes(p.type) ? [{ icon: GroupIcon, label: t('按此分组'), checked: c.group?.prop === p.id, run: () => db.set({ group: c.group?.prop === p.id ? undefined : { prop: p.id } }) }] : []),
      { icon: Sigma, label: t('底部统计'), children: () => calcMenu(db, p) },
    ]),
    ...(session.ai && db.writable.value && AI_FILL.has(p.type) ? [{ icon: Sparkles, label: t('用 AI 填写…'), run: o.fill }] : []),
    { divider: true },
    { icon: frozen ? PinOff : Pin, label: frozen && index ? t('取消冻结') : t('冻结到此列'), disabled: frozen && !index, run: () => db.set({ freeze: frozen ? undefined : index + 1 }) },
    { icon: WrapText, label: t('自动换行'), toggle: true, checked: c.wraps?.[p.id] ?? !!c.wrap, run: () => { const x = db.config.value, on = !(x.wraps?.[p.id] ?? !!x.wrap), { [p.id]: _, ...rest } = x.wraps ?? {}, wraps = on === !!x.wrap ? rest : { ...rest, [p.id]: on }; db.set({ wraps: Object.keys(wraps).length ? wraps : undefined }) } },
    ...(isTitle ? [] : [{ icon: EyeOff, label: t('隐藏'), run: () => db.toggleProp(p.id, false) }]),
    ...(s ? [
      { divider: true }, ...(isTitle ? [] : [{ icon: ArrowLeftToLine, label: t('在左侧插入'), children: insert('before') }]), { icon: ArrowRightToLine, label: t('在右侧插入'), children: insert('after') },
      ...(isTitle ? [] : [
        { icon: Copy, label: t('复制属性'), run: () => { const l = db.props.value, i = l.findIndex((x) => x.id === p.id), id = shortId(); void commit({ op: 'prop.create', database_id: db.id, id, name: `${p.name} (1)`, type: p.type, config: { ...p.config, mirror_id: undefined }, position: posBetween(p.position, l[i + 1]?.position) }, { label: t('复制属性') }) } },
        { icon: Trash2, label: t('删除属性'), danger: true, run: () => { void commit({ op: 'prop.delete', database_id: db.id, id: p.id }, { label: t('删除属性') }); toast(t('已删除属性「{name}」', { name: p.name }), { action: { label: t('撤销'), run: () => void commit({ op: 'prop.restore', database_id: db.id, id: p.id }, { undo: false }) } }) } },
      ]),
    ] : []),
  ]
}
