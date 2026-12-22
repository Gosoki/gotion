<script setup lang="ts">
/** 建议编辑的界面：底部工具条（逐条查看、全部处理）与指向某条建议时的卡片。 */
import type { Editor } from '@tiptap/core'
import { Check, ChevronDown, ChevronUp, PencilLine, X } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref, shallowRef } from 'vue'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { debounce } from '@/lib/util'
import { member } from '@/store/records'
import Avatar from '@/ui/Avatar.vue'
import { vTip } from '@/ui/floating'
import { suggesting, toggleSuggesting } from '@/store/suggesting'
import { collect, settle, type Suggestion } from './suggesting'

const p = defineProps<{ editor: Editor; pageId: string; root: HTMLElement | null; bar: boolean }>()
const list = shallowRef<Suggestion[]>([]), at = ref(-1), card = ref<{ s: Suggestion; x: number; y: number } | null>(null)
const read = () => { list.value = collect(p.editor.state.doc); if (card.value) card.value = null }
const later = debounce(read, 250), changed = ({ transaction }: { transaction: { docChanged: boolean } }) => { if (transaction.docChanged) later() }
const on = computed(() => suggesting.has(p.pageId))
function step(d: number) {
  if (!list.value.length) return
  at.value = (Math.max(at.value, d > 0 ? -1 : 0) + d + list.value.length) % list.value.length
  const s = list.value[at.value]!, el = find(s.id)
  el?.scrollIntoView({ block: 'center', behavior: 'smooth' })
  if (el) setTimeout(() => show(el, s.id), 320)
}
const find = (id: string) => p.root?.querySelector<HTMLElement>(`[data-sug-id="${id}"]`)
function show(el: Element, id: string) {
  const s = list.value.find((x) => x.id === id), r = el.getClientRects()[0] ?? el.getBoundingClientRect()
  if (s) card.value = { s, x: Math.min(innerWidth - 320, Math.max(8, r.left)), y: r.bottom + 6 > innerHeight - 170 ? r.top - 6 : r.bottom + 6 }
}
let wait = 0
const over = (e: PointerEvent) => {
  clearTimeout(wait)
  const el = (e.target as Element).closest?.('[data-sug-id]')
  if (el) wait = window.setTimeout(() => show(el, el.getAttribute('data-sug-id')!), e.pointerType === 'touch' ? 0 : 280)
  else if (card.value && !(e.target as Element).closest?.('.sug-card')) wait = window.setTimeout(() => { card.value = null }, 260)
}
const gone = () => { card.value = null }
/** 处理完把焦点还给正文，接着按撤销才是撤销这一步 */
function act(accept: boolean, id?: string) { settle(p.editor, accept, id); p.editor.view.focus(); read() }
onMounted(() => { read(); p.editor.on('transaction', changed); document.addEventListener('pointerover', over); document.addEventListener('scroll', gone, true) })
onBeforeUnmount(() => { p.editor.off('transaction', changed); document.removeEventListener('pointerover', over); document.removeEventListener('scroll', gone, true); clearTimeout(wait) })
const short = (s: string) => (s.length > 80 ? s.slice(0, 80) + '…' : s)
</script>

<template>
  <Teleport to="body">
    <div v-if="card" class="sug-card" :style="{ left: card.x + 'px', top: card.y + 'px', translate: card.y > 400 && find(card.s.id) && card.y < find(card.s.id)!.getBoundingClientRect().top ? '0 -100%' : undefined }">
      <div class="who"><Avatar :user="member(card.s.by) ?? { id: card.s.by, name: '?' }" :size="20" /><b class="ellipsis">{{ member(card.s.by)?.name ?? t('已离开的成员') }}</b><small>{{ ago(card.s.at) }}</small></div>
      <p v-if="card.s.del"><i class="d">{{ t('删除¦建议') }}</i>{{ short(card.s.del) }}</p>
      <p v-if="card.s.ins"><i class="a">{{ t('新增¦建议') }}</i>{{ short(card.s.ins) }}</p>
      <div v-if="editor.isEditable" class="row"><button class="btn sm primary" @click="act(true, card.s.id)"><Check :size="14" />{{ t('接受') }}</button><button class="btn sm" @click="act(false, card.s.id)"><X :size="14" />{{ t('拒绝') }}</button></div>
    </div>
    <div v-if="bar && editor.isEditable && (on || list.length)" class="sug-bar no-print">
      <button class="md" role="switch" :aria-checked="on" @click="toggleSuggesting(pageId)"><PencilLine :size="15" />{{ t('建议模式') }}<i class="switch" :class="{ on }" /></button>
      <template v-if="list.length"><i class="v" /><span class="n">{{ t('{n} 条建议', { n: list.length }) }}</span><button v-tip="t('上一条')" class="icon-btn sm" @click="step(-1)"><ChevronUp :size="16" /></button><button v-tip="t('下一条')" class="icon-btn sm" @click="step(1)"><ChevronDown :size="16" /></button><i class="v" /><button class="btn sm" @click="act(true)"><Check :size="14" />{{ t('全部接受') }}</button><button class="btn sm" @click="act(false)"><X :size="14" />{{ t('全部拒绝') }}</button></template>
      <span v-else class="hint">{{ t('现在的修改会先作为建议，等人确认') }}</span>
    </div>
  </Teleport>
</template>

<style scoped>
.sug-card { position: fixed; z-index: 60; width: 312px; padding: 12px 14px; border-radius: var(--r-3); background: var(--bg-raise); box-shadow: var(--shadow-3); font-size: 13px; display: grid; gap: 9px; }
.who { display: flex; align-items: center; gap: 8px; } .who b { font-weight: 600; } .who small { color: var(--fg-3); margin-left: auto; white-space: nowrap; }
p { overflow-wrap: anywhere; line-height: 1.5; } p i { font-style: normal; font-size: 12px; margin-right: 8px; padding: 1px 6px; border-radius: 4px; } .d { background: var(--b-red); color: var(--c-red); } .a { background: var(--b-green); color: var(--c-green); }
.sug-bar { position: fixed; left: 50%; bottom: 18px; translate: -50% 0; z-index: 40; display: flex; align-items: center; gap: 6px; height: 44px; padding: 0 10px; border-radius: 22px; background: var(--bg-raise); box-shadow: var(--shadow-3); font-size: 13px; white-space: nowrap; max-width: calc(100vw - 16px); overflow-x: auto; }
.md { display: flex; align-items: center; gap: 8px; padding: 0 6px; font-weight: 500; } .v { width: 1px; height: 18px; background: var(--line-2); margin: 0 4px; } .n { padding: 0 2px; color: var(--fg-2); } .hint { padding: 0 8px 0 4px; }
</style>
