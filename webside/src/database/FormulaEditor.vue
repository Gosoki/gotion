<script setup lang="ts">
/** 公式编辑：属性按名称书写、按 id 保存（改名不会坏），边写边看第一行的结果。 */
import { computed, nextTick, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { fuzzy, mod } from '@/lib/util'
import { dbs, liveProps } from '@/store/records'
import { rowsOf } from '@/store/sources'
import { commit } from '@/store/tx'
import { prefs } from '@/store/ui'
import type { Page, Prop } from '@/types'
import { mapProps } from './formula/lang'
import { DOCS } from './formula/docs'
import { compile, FUNCTIONS, run, type Val } from './formula/run'
import { ensureDb, propByRef, showVal, tableOf, valueOf } from './engine'
import { pageTitle } from '@/store/workspace'
import { rec } from '@/store/records'
import { PROP_ICONS } from './icons'

const p = defineProps<{ prop: Prop; row?: Page }>()
const emit = defineEmits<{ close: [] }>()
const d = computed(() => dbs.get(p.prop.database_id)!), list = computed(() => liveProps(d.value).filter((x) => x.id !== p.prop.id && x.type !== 'button'))
const toNames = (s: string) => mapProps(s, (id) => d.value.props.get(id)?.name)
const toIds = (s: string) => mapProps(s, (n) => list.value.find((x) => x.name === n)?.id)
const src = ref(''), box = ref<HTMLTextAreaElement | null>(null), caret = ref(0), at = ref(0)
onMounted(() => { src.value = safe(() => toNames(p.prop.config.expression ?? ''), p.prop.config.expression ?? ''); void nextTick(() => { box.value?.focus(); caret.value = src.value.length; box.value?.setSelectionRange(caret.value, caret.value) }) })
function safe<T>(f: () => T, d: T): T { try { return f() } catch { return d } }
const sample = computed(() => p.row ?? rowsOf(d.value).find((r) => !r.is_template))
const ERR = (m: string): string => { const [k, x = ''] = m.split(':'); return ({ unexpected_end: t('公式还没写完'), unknown_function: t('没有函数 {x}', { x }), unknown_prop: t('找不到属性「{x}」', { x }), unknown_name: t('不认识 {x}，文本要加引号', { x }), unterminated_string: t('引号没有闭合'), unexpected_token: t('这里多了一个 {x}', { x }), cycle: t('公式循环引用了自己'), need_date: t('这里需要日期'), need_argument: t('函数缺少参数'), too_complex: t('计算量过大') } as Record<string, string>)[k!] ?? t('公式有误') + (m ? `（${m}）` : '') }
const result = computed<{ v?: Val; error?: string }>(() => {
  if (!src.value.trim()) return {}
  try {
    const ids = toIds(src.value)
    compile(ids)
    const r = sample.value
    if (!r) return {}
    return { v: run(ids, { now: () => new Date(), weekStart: prefs.weekStart, id: () => r.id, table: (pg) => tableOf(pg?.id ?? r.id), prop: (ref_, pg) => { const x = pg ? rec.get(pg.id) : r; const pr = x?.db_id ? propByRef(pg ? ensureDb(x.db_id) : d.value, ref_) : undefined; if (!pr) throw new Error('unknown_prop:' + ref_); return valueOf(x!, pr) } }) }
  } catch (e) { return { error: ERR((e as Error).message) } }
})
/** 光标前正在输入的单词 */
const word = computed(() => /[\p{L}_][\p{L}\p{N}_]*$/u.exec(src.value.slice(0, caret.value))?.[0] ?? '')
const docs = DOCS()
const hints = computed(() => {
  const q = word.value
  const a = list.value.map((x) => ({ kind: 'prop' as const, label: x.name, prop: x, s: q ? fuzzy(q, x.name) + 5 : 1 })), b = FUNCTIONS.map((f) => ({ kind: 'fn' as const, label: f, prop: undefined, s: q ? fuzzy(q, f) : 0 }))
  return [...a, ...b].filter((x) => x.s >= 0 && (q ? x.s >= 0 : true)).filter((x) => !(q && x.s < 1)).sort((x, y) => y.s - x.s).slice(0, q ? 30 : 200)
})
const cur = computed(() => hints.value[at.value])
function insert(h: (typeof hints.value)[number]) {
  const a = src.value.slice(0, caret.value - word.value.length), b = src.value.slice(caret.value), x = h.kind === 'prop' ? `prop(${JSON.stringify(h.label)})` : `${h.label}(`
  src.value = a + x + b
  caret.value = a.length + x.length
  at.value = 0
  void nextTick(() => { box.value?.focus(); box.value?.setSelectionRange(caret.value, caret.value) })
}
function save() {
  if (result.value.error && src.value.trim()) return
  const e = safe(() => toIds(src.value.trim()), src.value.trim())
  if (e !== (p.prop.config.expression ?? '')) void commit({ op: 'prop.update', database_id: p.prop.database_id, id: p.prop.id, set: { config: { expression: e } } }, { label: t('编辑公式') })
  emit('close')
}
const track = () => { caret.value = box.value?.selectionStart ?? 0 }
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  if (e.key === 'Enter' && mod(e)) { e.preventDefault(); save() }
  else if (word.value && (e.key === 'ArrowDown' || e.key === 'ArrowUp') && hints.value.length) { e.preventDefault(); at.value = (at.value + (e.key === 'ArrowDown' ? 1 : -1) + hints.value.length) % hints.value.length }
  else if ((e.key === 'Tab' || (e.key === 'Enter' && !e.shiftKey)) && word.value && cur.value) { e.preventDefault(); insert(cur.value) }
}
</script>

<template>
  <div class="fx" @keydown.stop="key">
    <div class="edit"><textarea ref="box" v-model="src" spellcheck="false" rows="4" :placeholder="t('例如：prop(&quot;单价&quot;) * prop(&quot;数量&quot;)')" @input="track(); at = 0" @click="track" @keyup="track" /><button class="btn sm primary" :disabled="!!result.error" @click="save">{{ t('完成') }}</button></div>
    <div class="res" :class="{ bad: result.error }"><template v-if="result.error">{{ result.error }}</template><template v-else-if="src.trim() && sample"><span class="dimmer ellipsis">{{ pageTitle(sample) }}</span><span class="dimmer">=</span><b class="ellipsis">{{ showVal(result.v ?? null, prop) || t('（空）') }}</b></template><span v-else class="dimmer">{{ t('输入属性名或函数名会自动提示，Tab 补全') }}</span></div>
    <div class="body">
      <div class="list scroll"><button v-for="(h, i) in hints" :key="h.kind + h.label" :class="{ at: at === i }" @pointermove="at = i" @click="insert(h)"><component :is="h.prop ? PROP_ICONS[h.prop.type] : undefined" v-if="h.prop" :size="14" class="dim" /><i v-else class="f">ƒ</i><span class="ellipsis">{{ h.label }}</span></button></div>
      <div v-if="cur" class="doc"><template v-if="cur.kind === 'fn'"><code>{{ docs[cur.label]?.[0] ?? cur.label + '()' }}</code><p>{{ docs[cur.label]?.[1] }}</p><code v-if="docs[cur.label]?.[2]" class="ex">{{ docs[cur.label]![2] }}</code></template><template v-else><code>prop("{{ cur.label }}")</code><p v-if="cur.prop!.type === 'relation'">{{ t('关联返回条目列表，可接 .map(current.prop("属性"))') }}</p></template></div>
    </div>
  </div>
</template>

<style scoped>
.fx { width: min(620px, calc(100vw - 24px)); display: flex; flex-direction: column; }
.edit { display: flex; align-items: flex-end; gap: 8px; padding: 10px; background: var(--bg-soft); }
textarea { flex: 1; border: 0; background: none; resize: vertical; font: 13.5px/1.6 var(--mono); outline: none; min-height: 66px; }
.res { display: flex; gap: 7px; align-items: center; min-height: 34px; padding: 6px 12px; font-size: 13px; border-block: 1px solid var(--line); }
.bad { color: var(--danger); }
.body { display: grid; grid-template-columns: 210px 1fr; height: 236px; }
.list { padding: 5px; border-right: 1px solid var(--line); }
.list button { display: flex; align-items: center; gap: 8px; width: 100%; height: 28px; padding: 0 8px; border-radius: var(--r-2); }
.at { background: var(--bg-hover); }
.f { width: 14px; text-align: center; color: var(--fg-3); font-family: var(--serif); }
.doc { padding: 14px; font-size: 13px; color: var(--fg-2); overflow: auto; }
.doc p { margin: 8px 0; }
code { font: 13px/1.5 var(--mono); color: var(--fg); overflow-wrap: anywhere; }
.ex { display: block; padding: 8px 10px; background: var(--bg-soft); border-radius: var(--r-2); color: var(--fg-2); }
@media (max-width: 760px) { .body { grid-template-columns: 1fr; } .doc { display: none; } }
</style>
