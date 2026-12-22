<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { Database } from '@lucide/vue'
import { computed, defineAsyncComponent, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { page } from '@/store/workspace'
import PagePicker from '@/ui/PagePicker.vue'
import { justInserted } from '../slash'

const DatabaseView = defineAsyncComponent(() => import('@/database/DatabaseView.vue'))
const p = defineProps(nodeViewProps), at = ref<Element | null>(null), wrap = ref<any>(null)
const pg = computed(() => page(p.node.attrs.databaseId))
/** 引用别处的数据库时，视图保存在这个块自己名下（hostId），不影响原数据库的视图 */
function choose(id: string) { at.value = null; p.updateAttributes({ databaseId: id, hostId: p.node.attrs.id }) }
onMounted(() => { if (justInserted.delete(p.node.attrs.id)) setTimeout(() => { at.value = wrap.value?.$el.querySelector('button') }, 30) })
</script>

<template>
  <NodeViewWrapper ref="wrap" class="db-inline no-lasso" :class="{ sel: selected }" :data-id="node.attrs.id" contenteditable="false">
    <DatabaseView v-if="node.attrs.databaseId && pg" :id="node.attrs.databaseId" :host="node.attrs.hostId" :editable="editor.isEditable && !pg.trashed_at" />
    <div v-else-if="node.attrs.databaseId" class="fbox off">{{ pg === null ? t('数据库已删除，或你没有访问权限') : '…' }}</div>
    <button v-else class="fbox" :disabled="!editor.isEditable" @click="at = $event.currentTarget as Element"><Database :size="19" />{{ t('选择要引用的数据库') }}</button>
    <PagePicker v-if="at" :anchor="at" kind="database" @close="at = null" @pick="choose" />
  </NodeViewWrapper>
</template>
