<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { CornerUpRight } from '@lucide/vue'
import { computed } from 'vue'
import { t } from '@/lib/i18n'
import { clickMode, openPage } from '@/store/nav'
import { pageMenu } from '@/store/pageMenu'
import { openMenu } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import PageIcon from '@/ui/PageIcon.vue'
import { useCtx } from '../context'
import { hoverCard } from '../hovercard'

const p = defineProps(nodeViewProps), ctx = useCtx()
const pg = computed(() => page(p.node.attrs.pageId))
</script>

<template>
  <NodeViewWrapper class="plink" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false">
    <a v-if="pg" :href="`/p/${pg.id}`" data-own-link :class="{ gone: pg.trashed_at }" @click.prevent="openPage(pg.id, clickMode($event, ctx.openMode.value))" @contextmenu="openMenu($event, () => pageMenu(pg!.id))" @pointerenter="hoverCard(pg.id, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="pg.icon" :kind="pg.kind" :size="21" /><span class="ellipsis">{{ pageTitle(pg) }}</span><CornerUpRight v-if="pg.parent_id !== ctx.pageId" :size="13" class="dimmer" /><small v-if="pg.trashed_at">{{ t('在回收站中') }}</small></a>
    <span v-else class="gone">{{ pg === null ? t('页面已删除，或你没有访问权限') : '…' }}</span>
  </NodeViewWrapper>
</template>
