import { member } from '@/store/records'
import { page, pageTitle } from '@/store/workspace'
import type { Prop } from '@/types'
import { formatDate } from './dates'
import { placeName } from './geo'
import { t } from './i18n'

/** 动态里的属性值 → 可读文字 */
export function propLabelOf(p: Prop | undefined, v: any): string {
  if (v === null || v === undefined || v === '' || !p) return ''
  const opt = (id: string) => (p.config.options as { id: string; name: string }[] | undefined)?.find((o) => o.id === id)?.name ?? '?'
  switch (p.type) {
    case 'select': case 'status': return opt(v)
    case 'multi_select': return v.map(opt).join('、')
    case 'person': return v.map((i: string) => member(i)?.name ?? '?').join('、')
    case 'relation': case 'page_ref': return v.map((i: string) => pageTitle(page(i))).join('、')
    case 'date': return formatDate(v)
    case 'checkbox': return v ? t('是') : t('否')
    case 'files': return v.map((f: any) => f.name).join('、')
    case 'place': return placeName(v)
    default: return String(v)
  }
}
