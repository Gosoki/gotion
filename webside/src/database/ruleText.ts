import { t } from '@/lib/i18n'
import { member } from '@/store/records'
import { page, pageTitle } from '@/store/workspace'
import type { FilterRule, Prop } from '@/types'
import { dateRelLabel, isActive, kindOf, NO_VALUE, opLabel, optionOf, statusGroup } from './engine'

/** 一条筛选规则的简短说明，用在胶囊上 */
export function ruleText(r: FilterRule, p: Prop | undefined): string {
  if (!p) return t('属性已删除')
  const k = kindOf(p)
  if (!isActive(r)) return p.name
  if (NO_VALUE.has(r.op)) return `${p.name} ${opLabel(r.op, k)}`
  const a = Array.isArray(r.value) ? r.value : [r.value]
  let v: string
  if (k === 'select' || p.type === 'multi_select') v = a.map((x: string) => (x.startsWith?.('group:') ? statusGroup(x.slice(6)) : (optionOf(p, x)?.name ?? '?'))).join(', ')
  else if (['person', 'created_by', 'updated_by'].includes(p.type)) v = a.map((x: string) => (x === 'me' ? t('我') : (member(x)?.name ?? '?'))).join(', ')
  else if (k === 'multi') v = a.map((x: string) => pageTitle(page(x))).join(', ')
  else if (k === 'check') v = r.value ? t('已勾选') : t('未勾选')
  else if (r.op === 'within') { const one = r.value.dir === 'this', u = ({ day: one ? t('天¦本') : t('天¦单位'), week: one ? t('周¦本') : t('周¦单位'), month: one ? t('月¦本') : t('月¦单位'), year: one ? t('年¦本') : t('年¦单位') } as Record<string, string>)[r.value.unit]; v = r.value.dir === 'this' ? t('本{u}', { u: u! }) : r.value.dir === 'past' ? t('过去 {n} {u}', { n: r.value.n ?? 1, u: u! }) : t('未来 {n} {u}', { n: r.value.n ?? 1, u: u! }) } else if (k === 'date') v = a.map((x: string) => dateRelLabel(x)).join(' – ')
  else v = String(r.value)
  const op = ['is', 'contains', 'eq', 'within', 'between'].includes(r.op) ? ':' : ' ' + opLabel(r.op, k)
  return `${p.name}${op} ${v}`
}
