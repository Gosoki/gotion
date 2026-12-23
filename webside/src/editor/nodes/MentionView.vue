<script setup lang="ts">
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { AlarmClock } from '@lucide/vue'
import { computed, ref } from 'vue'
import { diffDays, formatDate, parseDate, type DateValue } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { clickMode, openPage } from '@/store/nav'
import { member } from '@/store/records'
import { panels } from '@/store/ui'
import { page, pageTitle } from '@/store/workspace'
import DatePicker from '@/ui/DatePicker.vue'
import PageIcon from '@/ui/PageIcon.vue'
import Popover from '@/ui/Popover.vue'
import { useCtx } from '../context'
import { hoverCard } from '../hovercard'

const p = defineProps(nodeViewProps), ctx = useCtx()
const a = computed(() => p.node.attrs), pg = computed(() => (a.value.kind === 'page' ? page(a.value.id) : null)), at = ref<Element | null>(null)
const date = computed<DateValue | null>(() => (a.value.start ? { start: a.value.start, ...(a.value.end ? { end: a.value.end } : {}), ...(a.value.remind ? { remind: a.value.remind } : {}) } : null))
const near = computed(() => date.value && Math.abs(diffDays(new Date(), parseDate(date.value.start))) < 2)
const setDate = (v: DateValue | null) => (v ? p.updateAttributes({ start: v.start, end: v.end ?? null, remind: v.remind ?? null }) : p.deleteNode())
</script>

<template>
  <NodeViewWrapper as="span" class="mention" :class="[a.kind, { sel: selected, due: a.kind === 'date' && a.remind }]" contenteditable="false">
    <a v-if="a.kind === 'page'" :href="`/p/${a.id}`" data-own-link @click.prevent="pg && openPage(a.id, clickMode($event, ctx.openMode.value))" @pointerenter="hoverCard(a.id, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="pg?.icon" :kind="pg?.kind" :size="17" /><span>{{ pg === null ? t('无权访问的页面') : pg ? pageTitle(pg) : '…' }}</span></a>
    <img v-else-if="a.kind === 'emoji'" :src="a.id" :alt="`:${a.label}:`" :title="`:${a.label}:`" draggable="false">
    <span v-else-if="a.kind === 'user'" role="button" @click="panels.person = { id: a.id, at: $event.currentTarget as Element }">@{{ member(a.id)?.name ?? a.label }}</span>
    <button v-else :disabled="!editor.isEditable" @click="at = $event.currentTarget as Element">@{{ formatDate(date, near ? 'relative' : 'auto') }}<AlarmClock v-if="a.remind" :size="13" /></button>
    <Popover v-if="at" :anchor="at" @close="at = null"><DatePicker :model-value="date" @update:model-value="setDate" @done="at = null" /></Popover>
  </NodeViewWrapper>
</template>
