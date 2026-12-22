<script setup lang="ts">
/** 触屏上贴着键盘的工具条：拖拽和快捷键在手机上不可用，用按钮补齐。 */
import type { Editor } from '@tiptap/core'
import { ArrowDown, ArrowUp, Bold, IndentDecrease, IndentIncrease, Italic, KeyboardOff, ListTodo, MoreHorizontal, Plus, Redo2, Undo2 } from '@lucide/vue'
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { currentRange, moveBlocks, turnInto } from './blocks'

const p = defineProps<{ editor: Editor }>()
const emit = defineEmits<{ menu: [] }>()
const on = ref(false), bottom = ref(0)
const fit = () => { const v = visualViewport; bottom.value = v ? Math.max(0, innerHeight - v.height - v.offsetTop) : 0 }
const key = (k: string, shift = false) => p.editor.view.someProp('handleKeyDown', (f) => f(p.editor.view, new KeyboardEvent('keydown', { key: k, shiftKey: shift })))
const move = (d: -1 | 1) => { const r = currentRange(p.editor.state), tr = r && moveBlocks(p.editor.state, r, d); if (tr) p.editor.view.dispatch(tr) }
const todo = () => { const r = currentRange(p.editor.state), tr = r && turnInto(p.editor.state, r, { type: 'taskList' }); if (tr) p.editor.view.dispatch(tr) }
const acts = [
  { icon: Plus, label: t('插入'), run: () => p.editor.chain().focus().insertContent('/').run() }, { icon: ListTodo, label: t('待办清单'), run: todo },
  { icon: Bold, label: t('粗体'), run: () => p.editor.chain().focus().toggleBold().run() }, { icon: Italic, label: t('斜体'), run: () => p.editor.chain().focus().toggleItalic().run() },
  { icon: IndentDecrease, label: t('减少缩进'), run: () => key('Tab', true) }, { icon: IndentIncrease, label: t('增加缩进'), run: () => key('Tab') },
  { icon: ArrowUp, label: t('上移'), run: () => move(-1) }, { icon: ArrowDown, label: t('下移'), run: () => move(1) },
  { icon: Undo2, label: t('撤销'), run: () => p.editor.commands.undo() }, { icon: Redo2, label: t('重做'), run: () => p.editor.commands.redo() },
  { icon: MoreHorizontal, label: t('更多'), run: () => emit('menu') }, { icon: KeyboardOff, label: t('收起键盘'), run: () => p.editor.commands.blur() },
]
const f = () => { on.value = true; fit() }, b = () => setTimeout(() => { on.value = p.editor.isFocused }, 100)
onMounted(() => { p.editor.on('focus', f); p.editor.on('blur', b); visualViewport?.addEventListener('resize', fit); visualViewport?.addEventListener('scroll', fit) })
onBeforeUnmount(() => { p.editor.off('focus', f); p.editor.off('blur', b); visualViewport?.removeEventListener('resize', fit); visualViewport?.removeEventListener('scroll', fit) })
</script>

<template>
  <Teleport to="body"><div v-if="on" class="mb" :style="{ bottom: bottom + 'px' }"><button v-for="a in acts" :key="a.label" :aria-label="a.label" @pointerdown.prevent @click="a.run()"><component :is="a.icon" :size="20" /></button></div></Teleport>
</template>

<style scoped>
.mb { position: fixed; left: 0; right: 0; z-index: 47; display: flex; overflow-x: auto; background: var(--bg-raise); border-top: 1px solid var(--line); padding: 2px 6px; scrollbar-width: none; }
button { flex: none; width: 44px; height: 42px; display: grid; place-items: center; color: var(--fg-2); }
</style>
