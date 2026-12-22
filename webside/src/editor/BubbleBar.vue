<script setup lang="ts">
/** 选中文字后的浮动工具栏。 */
import type { Editor } from '@tiptap/core'
import { Bold, ChevronDown, Code, Ellipsis, Italic, Link2, MessageSquarePlus, Sigma, Sparkles, Strikethrough, Underline, X, Check, ExternalLink } from '@lucide/vue'
import { NodeSelection, TextSelection } from '@tiptap/pm/state'
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { isUrl } from '@/lib/links'
import { fuzzy, keyLabel } from '@/lib/util'
import { listed, rec } from '@/store/records'
import { session } from '@/store/session'
import { menu, openMenu, type MenuItem } from '@/store/ui'
import { pageTitle } from '@/store/workspace'
import PageIcon from '@/ui/PageIcon.vue'
import { currentRange, turnInto } from './blocks'
import { COLORS } from './schema'
import { colorName, turnKinds } from './slash'

const p = defineProps<{ editor: Editor; canComment: boolean }>()
const emit = defineEmits<{ ai: []; comment: []; menu: [el: Element] }>()
const el = ref<HTMLElement | null>(null), show = ref(false), pos = ref({ x: 0, y: 0 }), tick = ref(0), linking = ref(false), href = ref('')
let down = false
const active = (n: string, a?: any) => { void tick.value; return p.editor.isActive(n, a) }
function update() {
  if (p.editor.isDestroyed) return // 换页时编辑器先卸载，延迟到来的事件不再处理
  tick.value++
  const s = p.editor.state.selection
  const ok = s instanceof TextSelection && !s.empty && p.editor.isEditable !== null && !!p.editor.state.doc.textBetween(s.from, s.to, ' ', ' ').trim() && !p.editor.isActive('codeBlock') && (p.editor.isEditable || p.canComment)
  // 焦点去了评论框等别处就收起来；协作者的改动也会触发这里，不能把它重新弹出
  const away = p.editor.isEditable && !p.editor.view.hasFocus() && !el.value?.contains(document.activeElement) && !menu.value
  if (!ok || away || down || p.editor.view.composing) { if (!linking.value || !ok) { show.value = false; linking.value = false } return }
  show.value = true
  void nextTick(place)
}
function place() {
  const s = p.editor.state.selection
  if (!el.value || s instanceof NodeSelection) return
  const a = p.editor.view.coordsAtPos(s.from), b = p.editor.view.coordsAtPos(s.to, -1), w = el.value.offsetWidth, h = el.value.offsetHeight
  const x = Math.max(8, Math.min((a.top === b.top ? (a.left + b.right) / 2 : a.left + 60) - w / 2, innerWidth - w - 8))
  pos.value = { x, y: a.top - h - 8 < 50 ? b.bottom + 8 : a.top - h - 8 }
}
const kind = computed(() => {
  void tick.value
  const e = p.editor, L = turnKinds()
  const find = (id: string) => L.find((k) => k.id === id)!
  for (const l of [1, 2, 3, 4]) if (e.isActive('heading', { level: l })) return find('h' + l)
  for (const [n, id] of [['taskList', 'todo'], ['bulletList', 'bullet'], ['orderedList', 'number'], ['callout', 'callout'], ['blockquote', 'quote'], ['toggleSummary', 'toggle']] as const) if (e.isActive(n)) return find(id)
  return find('text')
})
const turnMenu = (ev: MouseEvent) => openMenu(ev, turnKinds().map((k): MenuItem => ({ icon: k.icon, label: k.label, hint: k.hint, checked: k.id === kind.value.id, run: () => { const r = currentRange(p.editor.state), tr = r && turnInto(p.editor.state, r, k.turn!); if (tr) p.editor.view.dispatch(tr); p.editor.view.focus() } })), { width: 210 })
const mark = (n: string) => p.editor.chain().focus().toggleMark(n).run()
const last = ref<{ mark: 'color' | 'highlight'; color: string } | null>(JSON.parse(localStorage.getItem('gotion:last-color') ?? 'null'))
const current = computed(() => { void tick.value; return { c: p.editor.getAttributes('color').color as string | undefined, h: p.editor.getAttributes('highlight').color as string | undefined } })
function color(m: 'color' | 'highlight', c: string | null) {
  if (c) { p.editor.chain().focus().setMark(m, { color: c }).run(); last.value = { mark: m, color: c }; localStorage.setItem('gotion:last-color', JSON.stringify(last.value)) } else p.editor.chain().focus().unsetMark(m).run()
}
function colorMenu(ev: MouseEvent) {
  openMenu(ev, () => [
    ...(last.value ? [{ title: t('上次使用') }, { label: colorName(last.value.color), hint: keyLabel('mod+shift+h'), color: `var(--${last.value.mark === 'color' ? 'c' : 'b'}-${last.value.color})`, run: () => color(last.value!.mark, last.value!.color) }] : []),
    { title: t('文字颜色') }, { label: t('默认颜色'), color: 'var(--fg)', checked: !current.value.c, run: () => color('color', null) },
    ...COLORS.map((c): MenuItem => ({ label: colorName(c), color: `var(--c-${c})`, checked: current.value.c === c, run: () => color('color', c) })),
    { title: t('背景颜色') }, { label: t('默认背景'), color: 'var(--bg)', checked: !current.value.h, run: () => color('highlight', null) },
    ...COLORS.map((c): MenuItem => ({ label: colorName(c), color: `var(--b-${c})`, checked: current.value.h === c, run: () => color('highlight', c) })),
  ], { width: 200 })
}
// ── 链接 ─────────────────────────────────────────────────
const cur = computed(() => { void tick.value; return p.editor.getAttributes('link').href as string | undefined })
async function openLink() {
  if (!show.value) { p.editor.chain().extendMarkRange('link').run(); show.value = true }
  href.value = cur.value ?? ''
  linking.value = true
  await nextTick()
  place()
  el.value?.querySelector('input')?.focus()
}
const hits = computed(() => { const q = href.value.trim(); if (!q || isUrl(q)) return []; return [...rec.values()].filter((x) => listed(x)).map((x) => ({ x, s: fuzzy(q, x.title) })).filter((o) => o.s > 20).sort((a, b) => b.s - a.s).slice(0, 6).map((o) => o.x) })
function setLink(v = href.value.trim()) {
  linking.value = false
  if (!v) p.editor.chain().focus().extendMarkRange('link').unsetLink().run()
  else p.editor.chain().focus().extendMarkRange('link').setLink({ href: /^(https?:|mailto:|tel:|\/|#)/i.test(v) ? v : /^[^\s@]+@[^\s@]+$/.test(v) ? `mailto:${v}` : `https://${v}` }).run()
}
function math() { const { from, to } = p.editor.state.selection; p.editor.chain().focus().insertContentAt({ from, to }, { type: 'mathInline', attrs: { latex: p.editor.state.doc.textBetween(from, to, ' ') } }).run() }

const pd = (e: PointerEvent) => { if (!el.value?.contains(e.target as Node)) { down = p.editor.view.dom.contains(e.target as Node); if (linking.value && !menu.value) { linking.value = false; show.value = false } } }
const pu = () => { if (down) { down = false; setTimeout(update) } }
onMounted(() => {
  p.editor.on('selectionUpdate', update); p.editor.on('transaction', update)
  p.editor.on('blur', blur)
  addEventListener('pointerdown', pd, true); addEventListener('pointerup', pu, true); addEventListener('scroll', place, true)
})
onBeforeUnmount(() => { p.editor.off('selectionUpdate', update); p.editor.off('transaction', update); p.editor.off('blur', blur); removeEventListener('pointerdown', pd, true); removeEventListener('pointerup', pu, true); removeEventListener('scroll', place, true) })
function blur() { setTimeout(() => { if (!linking.value && !menu.value && !p.editor.isFocused && !el.value?.contains(document.activeElement)) show.value = false }, 120) }
defineExpose({ openLink, last })
</script>

<template>
  <Teleport to="body">
    <div v-if="show" ref="el" class="bar" role="toolbar" :aria-label="t('文字格式')" :style="{ transform: `translate(${pos.x}px,${pos.y}px)` }" @pointerdown="!linking && $event.preventDefault()">
      <div v-if="linking" class="link">
        <div class="row"><input v-model="href" class="input sm" :placeholder="t('粘贴网址，或搜索页面')" @keydown.enter.prevent="setLink(hits[0] ? `/p/${hits[0].id}` : undefined)" @keydown.esc.prevent.stop="linking = false; editor.view.focus()"><button class="icon-btn" :aria-label="t('确定')" @click="setLink()"><Check :size="16" /></button><a v-if="cur" class="icon-btn" :href="cur" target="_blank" rel="noopener" :aria-label="t('打开链接')"><ExternalLink :size="15" /></a><button v-if="cur" class="icon-btn" :aria-label="t('移除链接')" @click="setLink('')"><X :size="16" /></button></div>
        <button v-for="h in hits" :key="h.id" class="hit" @click="setLink(`/p/${h.id}`)"><PageIcon :icon="h.icon" :kind="h.kind" :size="16" /><span class="ellipsis">{{ pageTitle(h) }}</span></button>
      </div>
      <template v-else>
        <template v-if="editor.isEditable">
          <template v-if="session.ai"><button v-tip:top="t('用 AI 改写') + '|' + keyLabel('mod+j')" class="tx" @click="emit('ai'); show = false"><Sparkles :size="15" />AI</button><i /></template>
          <button class="tx" @click="turnMenu">{{ kind.label }}<ChevronDown :size="13" /></button><i />
          <button v-tip:top="t('粗体') + '|' + keyLabel('mod+b')" class="dup" :class="{ on: active('bold') }" @click="mark('bold')"><Bold :size="16" /></button>
          <button v-tip:top="t('斜体') + '|' + keyLabel('mod+i')" class="dup" :class="{ on: active('italic') }" @click="mark('italic')"><Italic :size="16" /></button>
          <button v-tip:top="t('下划线') + '|' + keyLabel('mod+u')" :class="{ on: active('underline') }" @click="mark('underline')"><Underline :size="16" /></button>
          <button v-tip:top="t('删除线') + '|' + keyLabel('mod+shift+s')" :class="{ on: active('strike') }" @click="mark('strike')"><Strikethrough :size="16" /></button>
          <button v-tip:top="t('行内代码') + '|' + keyLabel('mod+e')" :class="{ on: active('code') }" @click="mark('code')"><Code :size="16" /></button>
          <button v-tip:top="t('公式') + '|' + keyLabel('mod+shift+e')" @click="math"><Sigma :size="16" /></button>
          <button v-tip:top="t('链接') + '|' + keyLabel('mod+k')" :class="{ on: active('link') }" @click="openLink"><Link2 :size="16" /></button>
          <button v-tip:top="t('颜色')" class="tx" @click="colorMenu"><span class="A" :style="{ color: current.c ? `var(--c-${current.c})` : undefined, background: current.h ? `var(--b-${current.h})` : undefined }">A</span><ChevronDown :size="13" /></button>
        </template>
        <template v-if="canComment"><i v-if="editor.isEditable" /><button v-tip:top="t('评论') + '|' + keyLabel('mod+shift+m')" class="tx" @click="emit('comment'); show = false"><MessageSquarePlus :size="16" /><span>{{ t('评论') }}</span></button></template>
        <button v-if="editor.isEditable" v-tip:top="t('更多')" @click="emit('menu', $event.currentTarget as Element)"><Ellipsis :size="16" /></button>
      </template>
    </div>
  </Teleport>
</template>

<style scoped>
.bar { position: fixed; top: 0; left: 0; z-index: 48; display: flex; align-items: center; gap: 1px; padding: 4px; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-2); animation: pop .12s var(--ease); font: 14px var(--font); }
button { display: inline-flex; align-items: center; justify-content: center; gap: 4px; min-width: 28px; height: 28px; border-radius: var(--r-2); color: var(--fg-2); }
.bar > button:hover { background: var(--bg-hover); color: var(--fg); }
.on { color: var(--accent-text); background: var(--accent-soft); }
.tx { padding: 0 7px; font-weight: 500; font-size: 13px; }
.A { font-weight: 650; width: 19px; height: 19px; display: grid; place-items: center; border-radius: 4px; box-shadow: inset 0 0 0 1px var(--line-2); }
i { width: 1px; height: 18px; background: var(--line); margin: 0 3px; }
.link { width: 330px; }
.hit { display: flex; justify-content: flex-start; width: 100%; padding: 0 8px; height: 30px; gap: 8px; color: var(--fg); }
.hit:hover { background: var(--bg-hover); }
/* 手机：粗体斜体在底部工具条里已经有了，省出位置；还放不下就横向滑动 */
@media (max-width: 760px) { .bar { max-width: calc(100vw - 16px); overflow-x: auto; scrollbar-width: none; white-space: nowrap; } .bar > button, i { flex: none; } .bar > button { height: 34px; } .dup, .tx:has(+ button:last-child) span { display: none; } .link { width: calc(100vw - 24px); } }
</style>
