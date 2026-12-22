<script setup lang="ts">
import { NodeViewContent, nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Palette } from '@lucide/vue'
import { ref } from 'vue'
import { t } from '@/lib/i18n'
import { openMenu } from '@/store/ui'
import IconPicker from '@/ui/IconPicker.vue'
import PageIcon from '@/ui/PageIcon.vue'
import { COLORS } from '../schema'
import { colorName } from '../slash'

const p = defineProps(nodeViewProps), at = ref<Element | null>(null)
const colors = (e: MouseEvent) => openMenu(e, () => [null, ...COLORS].map((c) => ({ label: c ? colorName(c) : t('默认背景'), color: c ? `var(--b-${c})` : 'var(--bg-soft)', checked: (p.node.attrs.color ?? null) === c, run: () => p.updateAttributes({ color: c }) })))
</script>

<template>
  <NodeViewWrapper class="callout" :data-id="node.attrs.id" :data-callout="node.attrs.color">
    <button v-if="node.attrs.icon" class="co-ic" contenteditable="false" :disabled="!editor.isEditable" :aria-label="t('更改图标')" @click="at = $event.currentTarget as Element"><PageIcon :icon="node.attrs.icon" :size="21" /></button>
    <NodeViewContent class="co-body" />
    <button v-if="editor.isEditable" class="co-c" contenteditable="false" :aria-label="t('背景颜色')" @click="colors"><Palette :size="14" /></button>
    <IconPicker v-if="at" :anchor="at" :current="node.attrs.icon" @close="at = null" @pick="updateAttributes({ icon: $event })" />
  </NodeViewWrapper>
</template>
