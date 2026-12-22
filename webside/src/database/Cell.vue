<script setup lang="ts">
/** 属性值的只读显示。表格、卡片、页面属性、预览共用；编辑由外层负责。 */
import { Check, FileText, MapPin, TriangleAlert } from '@lucide/vue'
import { computed } from 'vue'
import { formatStamp } from '@/lib/dates'
import { located, placeName } from '@/lib/geo'
import { t } from '@/lib/i18n'
import { isUrl } from '@/lib/links'
import { mod } from '@/lib/util'
import { hoverCard } from '@/editor/hovercard'
import { lightbox } from '@/editor/lightbox'
import { thumb } from '@/store/files'
import { openPage } from '@/store/nav'
import { backlinksOf } from '@/store/backlinks'
import { mapLink } from '@/store/places'
import { dbs, isLocked, member } from '@/store/records'
import { page, pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import PageIcon from '@/ui/PageIcon.vue'
import ButtonCell from './ButtonCell.vue'
import { display, formatNumber, optionOf, options, showCalc, showVal, uniqueId, valueOf } from './engine'
import { isDate, text, type FPage, type FPerson, type FStyled, type Val } from './formula/run'
import { plain } from './links'
import OptionTag from './OptionTag.vue'

const p = defineProps<{ row: Page; prop: Prop; wrap?: boolean; links?: boolean; writable?: boolean; big?: boolean }>()
const emit = defineEmits<{ toggle: [] }>()
const raw = computed(() => p.row.props?.[p.prop.id])
const T = computed(() => p.prop.type)
const calc = computed<{ v: Val; error?: string }>(() => { if (T.value !== 'formula' && T.value !== 'rollup') return { v: null }; try { return { v: valueOf(p.row, p.prop) } } catch (e) { return { v: null, error: errorText((e as Error).message) } } })
function errorText(m: string) {
  const [k, x] = m.split(':')
  return ({ cycle: t('公式循环引用了自己'), unknown_prop: t('找不到属性「{x}」', { x: x ?? '' }), unknown_function: t('没有函数 {x}', { x: x ?? '' }) } as Record<string, string>)[k!] ?? t('公式有误')
}
const opts = computed(() => (T.value === 'multi_select' ? ((raw.value ?? []) as string[]).map((i) => optionOf(p.prop, i)).filter((x) => !!x) : []))
const status = computed(() => optionOf(p.prop, raw.value) ?? (T.value === 'status' ? options(p.prop)[0] : undefined))
const people = computed(() => (T.value === 'created_by' ? [p.row.created_by] : T.value === 'updated_by' ? [p.row.updated_by] : T.value === 'person' ? ((raw.value ?? []) as string[]) : []))
const pages = computed(() => (T.value === 'backlinks' ? backlinksOf(p.row) : T.value === 'relation' || T.value === 'page_ref' ? ((raw.value ?? []) as string[]) : []).map((id) => ({ id, p: page(id) })).filter((x) => x.p !== null && !x.p?.trashed_at))
const files = computed(() => (T.value === 'files' ? ((raw.value ?? []) as { name: string; url: string; mime?: string }[]) : []))
const isImg = (f: { url: string; mime?: string }) => f.mime?.startsWith('image/') || /\.(png|jpe?g|gif|webp|avif|svg)(\?|$)/i.test(f.url)
const target = computed(() => { if (T.value !== 'rollup') return undefined; const rel = dbs.get(p.prop.database_id)?.props.get(p.prop.config.relation_prop); return rel && dbs.get(rel.config.database_id)?.props.get(p.prop.config.target_prop) })
const tagOf = (name: Val) => target.value && ['select', 'status', 'multi_select'].includes(target.value.type) ? options(target.value).find((o) => o.name === name) : undefined
const list = computed(() => (Array.isArray(calc.value.v) ? calc.value.v : null))
const kind = (v: Val) => (v && typeof v === 'object' && !Array.isArray(v) ? v.$ : typeof v)
const single = computed(() => { const v = calc.value.v; if (T.value === 'rollup' && target.value && !Array.isArray(v)) return showCalc(p.prop.config.fn, v, { ...target.value, config: { ...target.value.config, ...(p.prop.config.format ? p.prop.config : {}) } }).replace(/^—$/, ''); return typeof v === 'number' ? formatNumber(v, p.prop.config) : isDate(v) ? showVal(v, p.prop) : text(v) })
const numeric = computed(() => { const v = T.value === 'number' ? raw.value : calc.value.v; return typeof v === 'number' ? v : null })
/** 数字可显示成进度条 / 圆环 */
const ratio = computed(() => (numeric.value === null || !p.prop.config.show || p.prop.config.show === 'number' ? null : Math.max(0, Math.min(1, numeric.value / (Number(p.prop.config.max) || (p.prop.config.format === 'percent' || (T.value === 'rollup' && p.prop.config.fn?.startsWith('percent')) ? 1 : 100))))))
const LINK = /(https?:\/\/[^\s<>"']+|\[\[[0-9a-f]{32}\]\])/g
const segs = computed(() => (T.value === 'text' ? String(raw.value ?? '').split(LINK).filter(Boolean) : []))
const href = computed(() => { const v = String(raw.value ?? ''); return T.value === 'email' ? `mailto:${v}` : T.value === 'phone' ? `tel:${v}` : isUrl(v) ? v : `https://${v}` })
const short = computed(() => String(raw.value ?? '').replace(/^https?:\/\/(www\.)?/, '').replace(/\/$/, ''))
function go(id: string, e: MouseEvent) { if (p.links || mod(e) || e.altKey) { e.stopPropagation(); openPage(id, mod(e) ? 'tab' : 'side') } }
function show(i: number) { const l = files.value.filter(isImg).map((f) => ({ src: f.url, name: f.name })); lightbox.value = { ...l[l.findIndex((x) => x.src === files.value[i]!.url)]!, list: l } }
</script>

<template>
  <span v-if="T === 'title'" class="c txt" :class="{ wrap }"><PageIcon v-if="row.icon" :icon="row.icon" :size="17" class="ti" />{{ row.title }}</span>
  <span v-else-if="T === 'text'" class="c txt" :class="{ wrap }"><template v-for="(s, i) in segs" :key="i"><a v-if="s.startsWith('http')" :href="s" target="_blank" rel="noopener noreferrer" @click.stop>{{ s }}</a><button v-else-if="s.startsWith('[[') && s.length === 36" class="pg in" tabindex="-1" @click="go(s.slice(2, 34), $event)" @pointerenter="hoverCard(s.slice(2, 34), $event)" @pointerleave="hoverCard('')"><PageIcon v-if="page(s.slice(2, 34))?.icon" :icon="page(s.slice(2, 34))!.icon" :size="15" /><span>{{ plain(s) }}</span></button><template v-else>{{ s }}</template></template></span>
  <span v-else-if="ratio !== null" class="c meter"><span class="num">{{ T === 'rollup' ? single : formatNumber(numeric!, prop.config) }}</span><svg v-if="prop.config.show === 'ring'" width="18" height="18" viewBox="0 0 18 18"><circle cx="9" cy="9" r="7" class="t" /><circle cx="9" cy="9" r="7" class="f" :stroke-dasharray="`${ratio * 43.98} 44`" transform="rotate(-90 9 9)" :style="{ stroke: `var(--c-${prop.config.color ?? 'green'})` }" /></svg><span v-else class="bar"><i :style="{ width: ratio * 100 + '%', background: `var(--c-${prop.config.color ?? 'green'})` }" /></span></span>
  <span v-else-if="T === 'number'" class="c num right">{{ typeof raw === 'number' ? formatNumber(raw, prop.config) : '' }}</span>
  <span v-else-if="T === 'select' || T === 'status'" class="c"><OptionTag v-if="status" :name="status.name" :color="status.color" :dot="T === 'status'" /></span>
  <span v-else-if="T === 'multi_select'" class="c many" :class="{ wrap }"><OptionTag v-for="o in opts" :key="o.id" :name="o.name" :color="o.color" /></span>
  <span v-else-if="T === 'checkbox'" class="c"><button class="check" :class="{ on: raw }" role="checkbox" :aria-checked="!!raw" :aria-label="prop.name" :disabled="!writable || isLocked(prop)" @click.stop="emit('toggle')"><Check v-if="raw" :size="12" :stroke-width="3.2" /></button></span>
  <span v-else-if="people.length" class="c many" :class="{ wrap }"><span v-for="u in people" :key="u" class="who"><Avatar :user="member(u) ?? { id: u, name: '?' }" :size="19" /><span class="ellipsis">{{ member(u)?.name ?? t('已离开的成员') }}</span></span></span>
  <span v-else-if="T === 'relation' || T === 'page_ref' || T === 'backlinks'" class="c many" :class="{ wrap }"><button v-for="x in pages" :key="x.id" class="pg" tabindex="-1" @click="go(x.id, $event)" @pointerenter="hoverCard(x.id, $event)" @pointerleave="hoverCard('')"><PageIcon v-if="x.p?.icon" :icon="x.p.icon" :size="16" /><FileText v-else :size="15" class="dimmer" /><span class="ellipsis">{{ x.p ? pageTitle(x.p) : '…' }}</span></button></span>
  <span v-else-if="T === 'files'" class="c many" :class="{ wrap }"><template v-for="(f, i) in files" :key="i"><img v-if="isImg(f)" :src="thumb(f.url, big ? 240 : 60)" :alt="f.name" loading="lazy" :class="{ big }" @click.stop="show(i)"><a v-else :href="f.url" target="_blank" rel="noopener" class="file" @click.stop><FileText :size="14" /><span class="ellipsis">{{ f.name || f.url }}</span></a></template></span>
  <span v-else-if="T === 'url' || T === 'email' || T === 'phone'" class="c txt" :class="{ wrap }"><a v-if="raw" :href="href" :target="T === 'url' ? '_blank' : undefined" rel="noopener noreferrer" @click.stop>{{ T === 'url' ? short : raw }}</a></span>
  <span v-else-if="T === 'place'" class="c" :class="{ wrap }"><template v-if="raw"><a v-if="located(raw)" class="loc" :href="mapLink(raw)" target="_blank" rel="noopener noreferrer" tabindex="-1" :aria-label="t('在地图中打开')" @click.stop><MapPin :size="14" /></a><MapPin v-else :size="14" class="dimmer" /><span class="txt" :class="{ wrap }">{{ placeName(raw) }}</span></template></span>
  <span v-else-if="T === 'created_time' || T === 'updated_time'" class="c txt num">{{ prop.config.format ? display(row, prop) : formatStamp(T === 'created_time' ? row.created_at : row.updated_at) }}</span>
  <span v-else-if="T === 'unique_id'" class="c txt num dim">{{ uniqueId(row, prop) }}</span>
  <span v-else-if="T === 'button'" class="c"><ButtonCell :row="row" :prop="prop" /></span>
  <span v-else-if="calc.error" class="c err"><TriangleAlert :size="13" />{{ calc.error }}</span>
  <span v-else-if="list" class="c many" :class="{ wrap }"><template v-for="(v, i) in list" :key="i"><OptionTag v-if="tagOf(v)" :name="tagOf(v)!.name" :color="tagOf(v)!.color" :dot="target?.type === 'status'" /><button v-else-if="kind(v) === 'page'" class="pg" tabindex="-1" @click="go((v as FPage).id, $event)"><span class="ellipsis">{{ (v as FPage).title }}</span></button><span v-else-if="kind(v) === 'person'" class="who"><Avatar :user="member((v as FPerson).id) ?? (v as FPerson)" :size="19" />{{ (v as FPerson).name }}</span><span v-else>{{ showVal(v, target ?? prop) }}{{ i < list.length - 1 ? ',' : '' }}</span></template></span>
  <span v-else-if="typeof calc.v === 'boolean'" class="c"><span class="check" :class="{ on: calc.v }"><Check v-if="calc.v" :size="12" :stroke-width="3.2" /></span></span>
  <span v-else-if="kind(calc.v) === 'styled'" class="c txt" :class="{ wrap }"><component :is="(calc.v as FStyled).href ? 'a' : 'span'" :href="(calc.v as FStyled).href" target="_blank" rel="noopener noreferrer" :class="(calc.v as FStyled).marks.map((m) => 'm-' + m)" :style="{ color: colorOf((calc.v as FStyled).marks), background: bgOf((calc.v as FStyled).marks) }" @click.stop>{{ (calc.v as FStyled).text }}</component></span>
  <span v-else class="c txt" :class="{ wrap, num: typeof calc.v === 'number' || T === 'date', right: typeof calc.v === 'number' }">{{ T === 'date' ? display(row, prop) : single }}</span>
</template>

<script lang="ts">
const NAMES = ['gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red']
const colorOf = (m: string[]) => { const c = m.find((x) => NAMES.includes(x)); return c ? `var(--c-${c})` : undefined }
const bgOf = (m: string[]) => { const c = m.find((x) => NAMES.includes(x.replace(/_background$/, '')) && x.endsWith('_background')); return c ? `var(--b-${c.replace('_background', '')})` : undefined }
</script>

<style scoped>
.c { display: flex; align-items: center; gap: 5px; min-width: 0; max-width: 100%; line-height: 1.45; }
.txt { display: block; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.txt.wrap { white-space: pre-wrap; overflow-wrap: anywhere; text-overflow: clip; }
.ti { vertical-align: -3px; margin-right: 6px; }
.right { justify-content: flex-end; text-align: right; }
.many { overflow: hidden; gap: 5px; }
.many.wrap { flex-wrap: wrap; }
.many > * { flex: none; max-width: 100%; }
.who, .file, .pg { display: inline-flex; align-items: center; gap: 5px; min-width: 0; }
.pg { border-radius: var(--r-1); padding: 0 2px; }
.pg span { border-bottom: 1px solid var(--line-2); line-height: 1.3; }
.pg.in { display: inline; font: inherit; } .pg.in :deep(svg), .pg.in :deep(img) { display: inline-block; vertical-align: -2px; margin-right: 3px; }
.pg:hover { background: var(--bg-hover); }
.file { padding: 1px 6px; border-radius: var(--r-1); background: var(--bg-hover); font-size: 13px; max-width: 200px; }
img { height: 24px; min-width: 24px; max-width: 72px; object-fit: cover; border-radius: 3px; cursor: zoom-in; box-shadow: 0 0 0 1px var(--line); }
img.big { height: 84px; max-width: 200px; border-radius: var(--r-1); }
a:not(.file) { text-decoration: underline; text-decoration-color: var(--line-2); text-underline-offset: 3px; }
a:not(.file):hover { text-decoration-color: currentColor; }
.c > svg { flex: none; } .loc { display: grid; color: var(--accent); } .loc:hover { color: var(--accent-text); }
.err { color: var(--danger); font-size: 13px; }
.meter { gap: 8px; width: 100%; justify-content: flex-end; }
.bar { flex: 1; max-width: 120px; height: 5px; border-radius: 3px; background: var(--bg-active); overflow: hidden; }
.bar i { display: block; height: 100%; border-radius: 3px; }
circle { fill: none; stroke-width: 2.6; }
circle.t { stroke: var(--bg-active); }
.m-b { font-weight: 650; } .m-i { font-style: italic; } .m-u { text-decoration: underline; } .m-s { text-decoration: line-through; } .m-c { font-family: var(--mono); font-size: .9em; background: var(--bg-hover); padding: 1px 4px; border-radius: 3px; }
</style>
