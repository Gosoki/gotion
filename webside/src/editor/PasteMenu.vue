<script setup lang="ts">
/** 粘贴网址后询问要变成什么；继续打字就自动保持链接。 */
import type { Editor } from '@tiptap/core'
import { AppWindow, Bookmark, Link2, Type } from '@lucide/vue'
import { computed, onBeforeUnmount, onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { embedUrl } from '@/lib/links'
import { insertBlock } from './slash'

const p = defineProps<{ editor: Editor; url: string; from: number; to: number }>()
const emit = defineEmits<{ close: [] }>()
const pos = computed(() => { const c = p.editor.view.coordsAtPos(p.from); return { left: c.left + 'px', top: c.bottom + 6 + 'px' } })
const at = ref(0)
const wipe = () => p.editor.chain().focus().deleteRange({ from: p.from, to: p.to }).run()
const title = async () => { try { return (await get(`/unfurl?url=${encodeURIComponent(p.url)}`)).title as string } catch { return '' } }
const items = computed(() => [
  { icon: Link2, label: t('保持链接'), run: () => {} },
  { icon: Type, label: t('用网页标题'), run: async () => { const s = await title(); if (s && p.editor.state.doc.textBetween(p.from, Math.min(p.to, p.editor.state.doc.content.size)) === p.url) p.editor.commands.insertContentAt({ from: p.from, to: p.to }, { type: 'text', text: s, marks: [{ type: 'link', attrs: { href: p.url } }] }) } },
  { icon: Bookmark, label: t('书签卡片'), run: () => { wipe(); insertBlock(p.editor, { type: 'bookmark', attrs: { url: p.url } }) } },
  ...(embedUrl(p.url) ? [{ icon: AppWindow, label: t('嵌入内容'), run: () => { wipe(); insertBlock(p.editor, { type: 'embed', attrs: { url: p.url } }) } }] : []),
])
function pick(i: number) { emit('close'); void items.value[i]!.run() }
function key(e: KeyboardEvent) {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); e.stopPropagation(); at.value = (at.value + (e.key === 'ArrowDown' ? 1 : -1) + items.value.length) % items.value.length }
  else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); pick(at.value) }
  else if (!['Shift', 'Meta', 'Control', 'Alt'].includes(e.key)) emit('close')
}
const down = (e: PointerEvent) => { if (!(e.target as HTMLElement).closest('.paste')) emit('close') }
onMounted(() => { addEventListener('keydown', key, true); addEventListener('pointerdown', down, true) })
onBeforeUnmount(() => { removeEventListener('keydown', key, true); removeEventListener('pointerdown', down, true) })
</script>

<template>
  <Teleport to="body"><div class="paste" :style="pos"><button v-for="(x, i) in items" :key="x.label" :class="{ at: at === i }" @mousedown.prevent @pointermove="at = i" @click="pick(i)"><component :is="x.icon" :size="15" />{{ x.label }}</button></div></Teleport>
</template>

<style scoped>
.paste { position: fixed; z-index: 55; width: 190px; padding: 5px; background: var(--bg-raise); border-radius: var(--r-3); box-shadow: var(--shadow-2); }
button { display: flex; align-items: center; gap: 9px; width: 100%; height: 30px; padding: 0 9px; border-radius: var(--r-2); }
.at { background: var(--bg-hover); }
</style>
