<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { computed } from 'vue'
import { openPage } from '@/store/nav'
import { ancestors, rec } from '@/store/records'
import { pageTitle } from '@/store/workspace'
import PageIcon from '@/ui/PageIcon.vue'
import { useCtx } from '../context'
defineProps(nodeViewProps)
const ctx = useCtx(), trail = computed(() => { const me = rec.get(ctx.pageId); return me ? [...ancestors(ctx.pageId), me] : [] })
</script>

<template>
  <NodeViewWrapper class="crumbb" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false"><template v-for="(c, i) in trail" :key="c.id"><span v-if="i" class="dimmer">/</span><button @click="openPage(c.id)"><PageIcon v-if="c.icon" :icon="c.icon" :size="15" />{{ pageTitle(c) }}</button></template></NodeViewWrapper>
</template>
