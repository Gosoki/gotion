<script setup lang="ts">
import { NodeViewContent, nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Plus } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import { shortId } from '@/lib/ids'
import { openMenu, promptBox } from '@/store/ui'

const p = defineProps(nodeViewProps), at = ref(0)
const tabs = computed(() => { const out: { label: string; id: string; pos: number; size: number }[] = []; let o = 1; p.node.forEach((n) => { out.push({ label: n.attrs.label, id: n.attrs.id, pos: o, size: n.nodeSize }); o += n.nodeSize }); return out })
const cur = computed(() => Math.min(at.value, tabs.value.length - 1))
const set = (i: number, label: string) => p.editor.view.dispatch(p.editor.state.tr.setNodeAttribute(p.getPos()! + tabs.value[i]!.pos, 'label', label))
function add() { const i = tabs.value.length; p.editor.chain().insertContentAt(p.getPos()! + p.node.nodeSize - 1, { type: 'tab', attrs: { label: t('标签 {n}', { n: i + 1 }), id: shortId() }, content: [{ type: 'paragraph' }] }).run(); at.value = i }
function more(i: number, e: MouseEvent) {
  if (!p.editor.isEditable) return
  const x = tabs.value[i]!
  openMenu(e, [
    { label: t('重命名'), run: async () => { const v = await promptBox({ title: t('重命名标签'), input: { value: x.label } }); if (v !== null) set(i, v) } },
    { label: t('左移'), disabled: !i, run: () => swap(i - 1) }, { label: t('右移'), disabled: i === tabs.value.length - 1, run: () => swap(i) },
    { label: t('删除标签'), danger: true, run: () => { if (tabs.value.length === 1) p.deleteNode(); else { const s = p.getPos()! + x.pos; p.editor.view.dispatch(p.editor.state.tr.delete(s, s + x.size)); at.value = Math.max(0, i - 1) } } },
  ])
}
function swap(i: number) { const a = tabs.value[i]!, b = p.node.child(i + 1), base = p.getPos()!; p.editor.view.dispatch(p.editor.state.tr.delete(base + a.pos + a.size, base + a.pos + a.size + b.nodeSize).insert(base + a.pos, b)); at.value = at.value === i ? i + 1 : at.value === i + 1 ? i : at.value }
</script>

<template>
  <NodeViewWrapper class="tabs" :class="{ sel: selected }" :data-id="node.attrs.id" :data-at="cur">
    <div class="tab-bar" contenteditable="false" role="tablist"><button v-for="(x, i) in tabs" :key="x.id ?? i" role="tab" :aria-selected="i === cur" :class="{ on: i === cur }" @click="i === cur ? more(i, $event) : (at = i)" @contextmenu.prevent="more(i, $event)">{{ x.label || t('未命名') }}</button><button v-if="editor.isEditable && tabs.length < 12" class="plus" :aria-label="t('添加标签')" @click="add"><Plus :size="14" /></button></div>
    <NodeViewContent class="tab-body" />
  </NodeViewWrapper>
</template>
