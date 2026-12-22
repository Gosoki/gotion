<script setup lang="ts">
/** 标题下方的整页讨论（没有锚点的讨论串）。 */
import { computed } from 'vue'
import { t } from '@/lib/i18n'
import { createDiscussion, useDiscussions } from '@/store/discussions'
import { session } from '@/store/session'
import { can } from '@/store/workspace'
import type { CommentSeg } from '@/types'
import Avatar from '@/ui/Avatar.vue'
import CommentInput from './CommentInput.vue'
import Thread from './Thread.vue'

const p = defineProps<{ id: string; composing: boolean }>()
const emit = defineEmits<{ done: []; open: [id: string] }>()
const list = useDiscussions(p.id), shown = computed(() => list.value.filter((d) => !d.anchor && !d.resolved_at))
async function send(b: CommentSeg[]) { const id = await createDiscussion(p.id, b); if (id) emit('done'); return !!id }
</script>

<template>
  <div v-if="shown.length || composing" class="pd">
    <Thread v-for="d in shown" :key="d.id" :d="d" :page-id="id" inline />
    <div v-if="composing && can(id, 'comment')" class="row" style="align-items: flex-start"><Avatar :user="session.user" :size="24" style="margin-top: 7px" /><div class="grow"><CommentInput :page-id="id" focus cancelable :placeholder="t('对整页留言…')" :send="send" @cancel="emit('done')" /></div></div>
  </div>
</template>

<style scoped>.pd { font: 14px/1.5 var(--font); padding: 10px 0 12px; margin-top: 8px; border-top: 1px solid var(--line); display: grid; gap: 10px; }</style>
