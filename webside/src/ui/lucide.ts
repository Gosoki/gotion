import { createLucideIcon } from '@lucide/vue'
import { shallowRef, type Component } from 'vue'

export interface IconSet { comps: Record<string, Component>; words: [name: string, search: string][] }
/** 全部线条图标（两千多个）单独成块：页面用到自选图标、或打开图标面板时才下载。 */
export const lucide = shallowRef<IconSet | null>(null)
/** 没搜索时排在最前面的一批，免得一打开全是箭头和对齐线 */
const COMMON = `file-text folder book book-open bookmark notebook-pen pencil list-checks square-check circle-check calendar clock alarm-clock target flag star heart
house building briefcase users user user-round message-circle mail phone megaphone bell inbox
rocket zap flame sparkles lightbulb brain puzzle wrench settings key lock shield bug code terminal database server cloud cpu laptop smartphone
chart-line chart-pie chart-column trending-up wallet credit-card receipt coins shopping-cart package truck gift tag ticket
graduation-cap microscope flask-conical atom languages globe map map-pin compass plane car train-front motorbike ship
sun moon cloud-rain snowflake leaf tree-pine sprout flower mountain waves-horizontal cat dog bird fish
coffee utensils cake apple pizza wine cooking-pot headphones camera image film gamepad-2 palette brush dumbbell trophy medal
baby stethoscope pill bed shirt scissors umbrella anchor archive link search`.split(/\s+/)
let loading: Promise<void> | undefined
export const loadLucide = () => (loading ??= import('virtual:lucide-set').then(({ default: all }) => {
  const rank = new Map(COMMON.map((n, i) => [n.replace(/(^|-)(\w)/g, (_, _d, c: string) => c.toUpperCase()), i])), at = (n: string) => rank.get(n) ?? 9999
  const list = Object.entries(all).sort(([a], [b]) => at(a) - at(b))
  lucide.value = {
    comps: Object.fromEntries(list.map(([name, [node]]) => [name, createLucideIcon({ name, size: 24, node } as any)])),
    words: list.map(([name, [, alias]]) => [name, `${name} ${alias}`.toLowerCase().replace(/-/g, '')]),
  }
}, () => { loading = undefined }))
