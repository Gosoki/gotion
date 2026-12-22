import { t } from './i18n'

/** 自动给新选项配色的顺序：相邻两个色相拉开，灰色留到最后。 */
export const AUTO_COLORS = ['blue', 'green', 'orange', 'purple', 'pink', 'yellow', 'red', 'brown', 'gray']
export const COLORS = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red']
export const colorName = (c: string) => ({ gray: t('灰色'), brown: t('棕色'), orange: t('橙色'), yellow: t('黄色'), green: t('绿色'), blue: t('蓝色'), purple: t('紫色'), pink: t('粉色'), red: t('红色') } as Record<string, string>)[c] ?? c
