<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { computed, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import Popover from '@/ui/Popover.vue'
import { renderMath } from '../katex'
import { justInserted } from '../slash'

const p = defineProps(nodeViewProps)
const inline = computed(() => p.node.type.name === 'mathInline'), at = ref<Element | null>(null), draft = ref(''), html = ref(''), wrap = ref<any>(null)
const src = computed(() => (at.value ? draft.value : p.node.attrs.latex))
watch(src, async (s) => { html.value = s ? await renderMath(s, !inline.value) : '' }, { immediate: true })
function open(e?: MouseEvent) { if (!p.editor.isEditable) return; draft.value = p.node.attrs.latex; at.value = (e?.currentTarget as Element) ?? wrap.value?.$el }
function close() {
  if (!at.value) return
  at.value = null
  if (inline.value && !draft.value.trim()) p.deleteNode()
  else if (draft.value !== p.node.attrs.latex) p.updateAttributes({ latex: draft.value })
}
onMounted(() => { if (justInserted.delete(p.node.attrs.id) || (inline.value && !p.node.attrs.latex && p.editor.isFocused)) setTimeout(() => open(), 30) })
const key = (e: KeyboardEvent) => { if (e.key === 'Enter' && (inline.value ? !e.shiftKey : e.metaKey || e.ctrlKey)) { e.preventDefault(); close(); p.editor.commands.focus(p.getPos()! + p.node.nodeSize) } }
</script>

<template>
  <NodeViewWrapper ref="wrap" :as="inline ? 'span' : 'div'" :class="[inline ? 'math-i' : 'math-b', { sel: selected, open: at }]" :data-id="node.attrs.id" contenteditable="false" @click="open">
    <!-- KaTeX 输出，trust 关闭，不含用户 HTML --><span v-if="html" v-html="html" /><span v-else class="dimmer">{{ inline ? t('公式¦数学') : t('点击输入公式') }}</span>
    <Popover v-if="at" :anchor="at" :width="inline ? 320 : 460" pad @close="close"><textarea v-model="draft" class="input mono" :rows="inline ? 2 : 5" autofocus spellcheck="false" placeholder="E = mc^2" @keydown.stop="key" /><p class="hint" style="margin-top: 6px">{{ inline ? t('LaTeX 语法，回车完成') : t('LaTeX 语法，⌘/Ctrl + 回车完成') }}</p></Popover>
  </NodeViewWrapper>
</template>

<style scoped>.mono { font-family: var(--mono); font-size: 13px; }</style>
