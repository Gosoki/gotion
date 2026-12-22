import { ArrowDownToLine, ArrowUpToLine, ListTree } from '@lucide/vue'
import { t } from '@/lib/i18n'
import { pageMenu } from '@/store/pageMenu'
import type { MenuItem } from '@/store/ui'
import type { Page } from '@/types'
import type { DbCtx } from './ctx'

export function rowMenu(db: DbCtx, row: Page, o: { group?: any; created?: (id: string) => void } = {}): MenuItem[] {
  const w = db.writable.value, sub = db.page.value?.settings?.subitems, add = (x: Parameters<DbCtx['create']>[0]) => { const id = db.create({ group: o.group, ...x }); o.created?.(id) }
  return [
    ...(w && !db.config.value.sorts?.length ? [{ icon: ArrowUpToLine, label: t('在上方插入'), run: () => add({ before: row }) }, { icon: ArrowDownToLine, label: t('在下方插入'), run: () => add({ after: row }) }] : []),
    ...(w && sub ? [{ icon: ListTree, label: t('添加子项'), run: () => add({ parent: row.id }) }] : []),
    ...(w ? [{ divider: true }] : []),
    ...pageMenu(row.id),
  ]
}
