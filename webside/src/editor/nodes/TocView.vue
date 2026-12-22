<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { computed } from 'vue'
import { t } from '@/lib/i18n'
import { outlines } from '@/store/presence'
import { useCtx } from '../context'
const p = defineProps(nodeViewProps), ctx = useCtx()
const heads = computed(() => outlines.get(ctx.pageId) ?? []), min = computed(() => Math.min(...heads.value.map((h) => h.level)))
function go(id: string) { const el = p.editor.view.dom.querySelector(`[data-id="${id}"]`); el?.scrollIntoView({ behavior: 'smooth', block: 'start' }) }
</script>

<template>
  <NodeViewWrapper class="tocb" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false"><button v-for="h in heads" :key="h.id" :style="{ paddingLeft: (h.level - min) * 22 + 4 + 'px' }" @click="go(h.id)">{{ h.text }}</button><span v-if="!heads.length" class="dimmer">{{ t('添加标题后，目录会显示在这里') }}</span></NodeViewWrapper>
</template>
