<script setup lang="ts">
/** 用 AI 按行填一列：先逐条生成给人看，确认后一次写入，可以一次撤销。 */
import { Braces, Sparkles, Square } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, reactive, ref } from 'vue'
import { ApiError, post } from '@/lib/api'
import { t } from '@/lib/i18n'
import { useDb } from '@/database/ctx'
import { options } from '@/database/engine'
import { isEmpty } from '@/database/formula/run'
import { fromText, Pool, rawOf, setMany, toText } from '@/database/values'
import { commit } from '@/store/tx'
import { openMenu, toast } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import type { Page, Prop } from '@/types'
import Dialog from '@/ui/Dialog.vue'
import { stream } from './stream'

const p = defineProps<{ prop: Prop }>(), emit = defineEmits<{ close: [] }>()
const db = useDb(), saved = p.prop.config.ai ?? {}, ask = ref<string>(saved.ask ?? ''), body = ref<boolean>(!!saved.body), all = ref(false), only = ref(true), el = ref<HTMLTextAreaElement | null>(null)
const choice = ['select', 'status', 'multi_select'].includes(p.prop.type), others = computed(() => db.props.value.filter((x) => x.id !== p.prop.id && x.type !== 'button'))
const rows = computed(() => db.rows.value.filter((r) => all.value || isEmpty(rawOf(r, p.prop))))
interface Got { row: Page; text: string; v?: any; err?: string }
const got = reactive<Got[]>([]), busy = ref(false), total = ref(0), pool = new Pool(), ok = computed(() => got.filter((x) => x.v !== undefined))
let ctl: AbortController | undefined
const vars = (e: MouseEvent) => openMenu(e, others.value.map((x) => ({ label: x.name, run: () => { const a = el.value!, i = a.selectionStart; ask.value = ask.value.slice(0, i) + `{{${x.name}}}` + ask.value.slice(a.selectionEnd); void nextTick(() => a.focus()) } })), { search: others.value.length > 8 })
async function run() {
  if (!ask.value.trim() || busy.value) return
  got.length = 0; busy.value = true; ctl = new AbortController()
  const list = [...rows.value], sig = ctl.signal, names = options(p.prop).map((o) => o.name)
  total.value = list.length
  if (db.structural.value && (saved.ask !== ask.value || !!saved.body !== body.value)) void commit({ op: 'prop.update', database_id: db.id, id: p.prop.id, set: { config: { ...db.d.props.get(p.prop.id)!.config, ai: { ask: ask.value, body: body.value } } } }, { undo: false })
  const need = [`Fill in "${p.prop.name}".`, choice && names.length && only.value ? `Choose ${p.prop.type === 'multi_select' ? 'one or more (comma separated)' : 'exactly one'} of: ${names.join(' | ')}` : '', p.prop.type === 'number' ? 'Reply with a number.' : '', p.prop.type === 'date' ? 'Reply with a date as YYYY-MM-DD.' : '', p.prop.type === 'checkbox' ? 'Reply with yes or no.' : ''].filter(Boolean).join(' ')
  try {
    const texts: Record<string, string> = {}
    if (body.value) for (let i = 0; i < list.length; i += 300) Object.assign(texts, await post('/pages/excerpts', { ids: list.slice(i, i + 300).map((r) => r.id) }))
    const queue = [...list]
    await Promise.all([0, 1].map(async () => {  // 同时两条：本地模型一般也就吃得下这么多
      for (let r = queue.shift(); r && !sig.aborted; r = queue.shift()) {
        const row = r, arg = ask.value.replace(/\{\{([^{}]+)\}\}/g, (m, n) => { const x = others.value.find((y) => y.name === n.trim()); return x ? toText(row, x) : m })
        const text = [...others.value.map((x) => [x.name, toText(row, x)]).filter(([, v]) => v).map(([n, v]) => `${n}: ${v}`), texts[row.id] ?? ''].join('\n')
        const one: Got = { row, text: '' }
        try {
          one.text = await stream('/ai/write', { task: 'fill', arg: `${arg}\n${need}`, text }, () => {}, { signal: sig })
          const known = !choice || !only.value || !names.length || one.text.split(/[,，、|]/).every((v) => names.some((n) => n.toLowerCase() === v.trim().toLowerCase()))
          one.v = known ? fromText(p.prop, one.text, pool) : undefined
          if (one.v === undefined || one.v === null) { one.v = undefined; one.err = t('不能用作这个属性的值') }
        } catch (e) {
          if ((e as Error).name === 'AbortError') return
          if ((e as ApiError).code !== 'ai_failed') { ctl!.abort(); throw e }
          one.err = (e as ApiError).message
        }
        got.push(one)
      }
    }))
  } catch (e) { toast((e as Error).message, { kind: 'error' }) } finally { busy.value = false }
}
function save() { setMany(ok.value.map((x) => ({ id: x.row.id, p: p.prop, v: x.v })), pool.ops(), t('AI 填写')); toast(t('已填写 {n} 条', { n: ok.value.length }), { kind: 'success' }); emit('close') }
onBeforeUnmount(() => ctl?.abort())
</script>

<template>
  <Dialog :title="t('用 AI 填写「{name}」', { name: prop.name })" :width="600" @close="emit('close')">
    <div class="af">
      <div class="tx"><textarea ref="el" v-model="ask" class="input" rows="3" autofocus :placeholder="t('例如：用一句话概括这条记录；或者：根据备注判断属于哪一类')" :aria-label="t('要求')" /><button class="btn sm ghost" @click="vars"><Braces :size="13" />{{ t('插入属性') }}</button></div>
      <div class="op">
        <button role="switch" :aria-checked="!all" @click="all = !all"><i class="switch" :class="{ on: !all }" />{{ t('只填空着的') }}</button><button role="switch" :aria-checked="body" @click="body = !body"><i class="switch" :class="{ on: body }" />{{ t('也看正文开头') }}</button>
        <button v-if="choice" role="switch" :aria-checked="only" @click="only = !only"><i class="switch" :class="{ on: only }" />{{ t('只用已有选项') }}</button>
      </div>
      <div v-if="got.length || busy" class="ls scroll"><div v-for="x in got" :key="x.row.id" class="g"><span class="ellipsis dim">{{ pageTitle(x.row) }}</span><span :class="{ er: x.err }">{{ x.err ? `${x.err}${x.text ? `：${x.text.slice(0, 60)}` : ''}` : x.text }}</span></div></div>
      <footer><small class="dim grow">{{ busy ? t('{a} / {b}', { a: got.length, b: total }) : got.length ? t('看一下没问题再写入，写入后可以撤销') : t('会处理当前视图里的 {n} 条', { n: rows.length }) }}</small>
        <button v-if="busy" class="btn" @click="ctl?.abort()"><Square :size="12" fill="currentColor" />{{ t('停止') }}</button>
        <template v-else><button class="btn" :class="{ primary: !ok.length }" :disabled="!ask.trim() || !rows.length" @click="run"><Sparkles :size="14" />{{ got.length ? t('重新生成') : t('生成') }}</button><button v-if="ok.length" class="btn primary" @click="save">{{ t('写入 {n} 条', { n: ok.length }) }}</button></template>
      </footer>
    </div>
  </Dialog>
</template>

<style scoped>
.af { display: grid; gap: 12px; padding: 6px 22px 20px; min-height: 0; } .tx { display: grid; gap: 4px; justify-items: start; } .tx .input { width: 100%; height: auto; padding: 8px 11px; resize: vertical; } .op { display: flex; flex-wrap: wrap; gap: 8px 20px; } .op button { display: flex; align-items: center; gap: 8px; }
.ls { max-height: 300px; border-radius: var(--r-3); box-shadow: 0 0 0 1px var(--line); } .g { display: grid; grid-template-columns: 1fr 1.6fr; gap: 12px; padding: 8px 12px; } .g + .g { border-top: 1px solid var(--line); } .er { color: var(--danger); }
footer { display: flex; align-items: center; gap: 8px; }
</style>
