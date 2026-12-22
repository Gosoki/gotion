<script setup lang="ts">
/** 就工作区里的内容提问，回答带出处。只会用到提问的人看得见的页面。 */
import { ArrowUp, Copy, Sparkles, Square } from '@lucide/vue'
import { nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { ApiError } from '@/lib/api'
import { t } from '@/lib/i18n'
import { copyText } from '@/lib/util'
import { currentPageId, openPage } from '@/store/nav'
import { rec, ws } from '@/store/records'
import { toast } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import { mdPreview } from '@/editor/markdown'
import Dialog from '@/ui/Dialog.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { stream, termsOf, type Source } from './stream'

const p = defineProps<{ first: string }>(), emit = defineEmits<{ close: [] }>()
interface QA { q: string; a: string; sources: Source[]; err?: string; busy: boolean }
const list = ref<QA[]>([]), q = ref(''), here = ref(!!currentPageId.value), page = currentPageId.value, scroll = ref<HTMLElement | null>(null), input = ref<HTMLTextAreaElement | null>(null)
let ctl: AbortController | undefined
const down = () => nextTick(() => scroll.value?.scrollTo({ top: scroll.value.scrollHeight }))
async function ask(text = q.value.trim()) {
  if (!text || list.value.at(-1)?.busy) return
  q.value = ''
  const history = list.value.filter((x) => x.a).slice(-4).flatMap((x) => [{ role: 'user', text: x.q }, { role: 'assistant', text: x.a.slice(0, 8000) }]), prev = list.value.at(-1)
  list.value.push({ q: text, a: '', sources: [], busy: true })
  const cur = list.value.at(-1)!
  void down()
  ctl = new AbortController()
  // 追问往往省略主语，把上一个问题里的词也带上
  try { await stream('/ai/ask', { workspace_id: ws.info!.id, question: text, terms: [...termsOf(text), ...(prev ? termsOf(prev.q) : [])].slice(0, 64), history, page_id: here.value ? page : null }, (x) => { cur.a = x; void down() }, { signal: ctl.signal, sources: (l) => { cur.sources = l } }) } catch (e) { if ((e as Error).name !== 'AbortError') cur.err = (e as ApiError).message } finally { cur.busy = false; void down() }
}
/** 回答里的 [1] 变成可点的角标 */
const html = (x: QA) => mdPreview(x.a).replace(/\[(\d{1,2})\](?!\()/g, (m, n) => (x.sources[n - 1] ? `<button class="ref" data-n="${n}" title="${x.sources[n - 1]!.title.replace(/[&<>"]/g, '')}">${n}</button>` : m))
const used = (x: QA) => x.sources.map((s, i) => ({ s, n: i + 1 })).filter(({ n }) => x.a.includes(`[${n}]`))
function open(id: string) { emit('close'); openPage(id) }
function click(e: MouseEvent, x: QA) { const n = (e.target as Element).closest<HTMLElement>('.ref')?.dataset.n; if (n) open(x.sources[Number(n) - 1]!.id) }
onMounted(() => { input.value?.focus(); if (p.first) void ask(p.first) })
onBeforeUnmount(() => ctl?.abort())
</script>

<template>
  <Dialog :title="t('问 AI')" :width="720" @close="emit('close')">
    <div class="ak">
      <div ref="scroll" class="ls scroll">
        <div v-if="!list.length" class="empty"><Sparkles :size="34" :stroke-width="1.4" /><span>{{ t('问问这个工作区里记过的东西，回答会注明出自哪一页') }}</span></div>
        <section v-for="(x, i) in list" :key="i"><h4>{{ x.q }}</h4><div v-if="x.a" class="aimd" @click="click($event, x)" v-html="html(x)" /><p v-else-if="x.busy" class="dim">{{ x.sources.length ? t('找到 {n} 页，正在读…', { n: x.sources.length }) : t('正在找…') }}</p><p v-if="x.err" class="er">{{ x.err }}</p>
          <div v-if="!x.busy && x.a" class="row ft"><button v-for="{ s, n } in used(x)" :key="s.id" class="so" @click="open(s.id)"><small>{{ n }}</small><PageIcon :icon="s.icon" :size="14" /><span class="ellipsis">{{ rec.get(s.id) ? pageTitle(rec.get(s.id)!) : s.title || t('无标题') }}</span></button><span class="grow" /><button v-tip="t('复制')" class="icon-btn sm" @click="copyText(x.a); toast(t('已复制'))"><Copy :size="14" /></button></div>
        </section>
      </div>
      <div class="in"><textarea ref="input" v-model="q" rows="1" :placeholder="list.length ? t('接着问…') : t('想找什么？')" :aria-label="t('问题')" @keydown.enter.exact="!$event.isComposing && ($event.preventDefault(), ask())" /><button v-if="list.at(-1)?.busy" class="icon-btn" :aria-label="t('停止')" @click="ctl?.abort()"><Square :size="14" fill="currentColor" /></button><button v-else class="btn primary sm" :disabled="!q.trim()" :aria-label="t('发送')" @click="ask()"><ArrowUp :size="16" /></button></div>
      <button v-if="page && rec.get(page)" class="here" role="switch" :aria-checked="here" @click="here = !here"><i class="switch" :class="{ on: here }" />{{ t('优先看当前页「{name}」', { name: pageTitle(rec.get(page)!) }) }}</button>
    </div>
  </Dialog>
</template>

<style scoped>
.ak { display: flex; flex-direction: column; height: min(560px, 70vh); padding: 0 20px 16px; } .ls { flex: 1; min-height: 0; margin: 0 -8px; padding: 0 8px; } .empty { height: 100%; } .empty span { max-width: 280px; text-align: center; }
section { padding: 14px 0; } section + section { border-top: 1px solid var(--line); } h4 { font-size: 16px; font-weight: 600; margin-bottom: 8px; } .er { color: var(--danger); }
.aimd :deep(.ref) { display: inline-grid; place-items: center; min-width: 17px; height: 17px; padding: 0 4px; margin: 0 2px; border-radius: 5px; background: var(--accent-soft); color: var(--accent-text); font: 600 11px var(--font); vertical-align: 2px; } .aimd :deep(.ref:hover) { background: var(--accent); color: var(--accent-fg); }
.ft { flex-wrap: wrap; gap: 6px; margin-top: 10px; } .so { display: flex; align-items: center; gap: 6px; max-width: 220px; height: 27px; padding: 0 9px; border-radius: 14px; box-shadow: 0 0 0 1px var(--line-2); font-size: 13px; } .so:hover { background: var(--bg-hover); } .so small { color: var(--accent-text); font-weight: 600; }
.in { display: flex; align-items: flex-end; gap: 8px; padding: 8px 8px 8px 13px; border-radius: var(--r-3); box-shadow: 0 0 0 1px var(--line-2); } .in:focus-within { box-shadow: 0 0 0 2px var(--accent); } textarea { flex: 1; min-width: 0; border: 0; background: none; outline: none; resize: none; font: 15px/1.5 var(--font); color: var(--fg); field-sizing: content; max-height: 130px; padding: 3px 0; }
.here { display: flex; align-items: center; gap: 8px; align-self: flex-start; margin-top: 10px; font-size: 13px; color: var(--fg-2); max-width: 100%; }
@media (max-width: 760px) { textarea { font-size: 16px; } .ak { height: 74dvh; } }
</style>
