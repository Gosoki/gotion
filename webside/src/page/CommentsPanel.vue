<script setup lang="ts">
import { MessageSquareText, X } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { activeThread, createDiscussion, draft, useDiscussions } from '@/store/discussions'
import { isMobile } from '@/store/ui'
import { can } from '@/store/workspace'
import type { CommentSeg, Discussion } from '@/types'
import CommentInput from './CommentInput.vue'
import Thread from './Thread.vue'

const p = defineProps<{ id: string; focus?: string }>()
const emit = defineEmits<{ close: []; locate: [d: Discussion] }>()
const list = useDiscussions(p.id), tab = ref<'open' | 'done'>('open'), opened = ref(p.focus ?? ''), el = ref<HTMLElement | null>(null)
const shown = computed(() => list.value.filter((d) => (tab.value === 'done') === !!d.resolved_at)), doneCount = computed(() => list.value.filter((d) => d.resolved_at).length)
const mine = computed(() => (draft.value?.pageId === p.id ? draft.value : null))
watch([() => p.focus, () => list.value.length], ([id]) => {
  if (!id) return
  const d = list.value.find((x) => x.id === id)
  if (!d) return
  opened.value = id; activeThread.value = id; tab.value = d.resolved_at ? 'done' : 'open'
  void nextTick(() => el.value?.querySelector(`[data-d="${id}"]`)?.scrollIntoView({ block: 'nearest', behavior: 'smooth' }))
}, { immediate: true })
async function start(b: CommentSeg[]) { const d = mine.value, id = await createDiscussion(p.id, b, d?.anchor ?? null, d?.quote ?? ''); if (id) { draft.value = null; opened.value = id; tab.value = 'open' } return !!id }
function open(d: Discussion) { if (opened.value !== d.id) { opened.value = d.id; activeThread.value = d.id; if (d.anchor) emit('locate', d) } }
const cancel = () => { draft.value = null }
const esc = (e: KeyboardEvent) => { if (e.key === 'Escape' && el.value?.contains(document.activeElement) && !e.defaultPrevented) { e.preventDefault(); emit('close') } }
onMounted(() => addEventListener('keydown', esc))
onBeforeUnmount(() => { removeEventListener('keydown', esc); cancel(); activeThread.value = '' })
</script>

<template>
  <aside ref="el" class="cp no-print" :class="{ mob: isMobile }" :aria-label="t('评论')">
    <header><button :class="{ on: tab === 'open' }" @click="tab = 'open'">{{ t('评论') }}</button><button :class="{ on: tab === 'done' }" @click="tab = 'done'">{{ t('已解决') }}<small v-if="doneCount">{{ doneCount }}</small></button><span class="grow" /><button class="icon-btn" :aria-label="t('关闭')" @click="emit('close')"><X :size="17" /></button></header>
    <div class="ls scroll">
      <div v-if="mine" class="new"><div class="q">{{ mine.quote }}</div><CommentInput :key="mine.quote" :page-id="id" focus cancelable :send="start" @cancel="cancel" /></div>
      <div v-for="d in shown" :key="d.id" @click="open(d)"><Thread :d="d" :page-id="id" :open="opened === d.id" @locate="emit('locate', d)" /></div>
      <div v-if="!shown.length && !mine" class="empty"><MessageSquareText :size="30" :stroke-width="1.4" /><span>{{ tab === 'open' ? t('选中正文里的文字即可评论，也可以在下面对整页留言。') : t('还没有解决过的讨论') }}</span></div>
    </div>
    <footer v-if="can(id, 'comment') && !mine"><CommentInput :page-id="id" :placeholder="t('对整页留言…')" :send="start" /></footer>
  </aside>
</template>

<style scoped>
.cp { width: 350px; flex: none; border-left: 1px solid var(--line); background: var(--bg-side); display: flex; flex-direction: column; min-height: 0; font: 14px/1.5 var(--font); animation: in .18s var(--ease); } @keyframes in { from { transform: translateX(20px); opacity: 0; } }
.mob { position: fixed; inset: 20dvh 0 0; width: auto; z-index: 42; border-radius: var(--r-4) var(--r-4) 0 0; box-shadow: var(--shadow-3); border: 0; }
header { display: flex; align-items: center; gap: 2px; padding: 10px 10px 6px 14px; } header > button:not(.icon-btn) { height: 28px; padding: 0 9px; border-radius: var(--r-2); color: var(--fg-3); font-weight: 550; } header .on { color: var(--fg) !important; background: var(--bg-hover); } header small { margin-left: 5px; }
.ls { flex: 1; min-height: 0; padding: 6px 12px 20px; display: flex; flex-direction: column; gap: 10px; }
.new { padding: 12px; border-radius: var(--r-3); background: var(--bg-raise); box-shadow: var(--shadow-2); display: grid; gap: 9px; } .q { border-left: 2.5px solid var(--t-yellow); padding-left: 9px; color: var(--fg-3); font-size: 13px; display: -webkit-box; -webkit-line-clamp: 3; -webkit-box-orient: vertical; overflow: hidden; }
footer { padding: 10px 12px 14px; border-top: 1px solid var(--line); }
</style>
