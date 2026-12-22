<script setup lang="ts">
import { Check, X } from '@lucide/vue'
import { computed, onMounted, ref } from 'vue'
import { t } from '@/lib/i18n'
import { fuzzy } from '@/lib/util'
import { member, ws } from '@/store/records'
import { isMe } from './engine'
import Avatar from '@/ui/Avatar.vue'

const p = withDefaults(defineProps<{ modelValue: string[]; single?: boolean; initial?: string; me?: boolean }>(), { initial: '' })
const emit = defineEmits<{ 'update:modelValue': [v: string[]]; done: [] }>()
const q = ref(p.initial), at = ref(0), input = ref<HTMLInputElement | null>(null)
onMounted(() => input.value?.focus({ preventScroll: true }))
const list = computed(() => {
  const l = [...ws.members].sort((a, b) => Number(isMe(b.id)) - Number(isMe(a.id))).map((m) => ({ id: m.id, name: m.name, email: m.email, user: m as any }))
  if (p.me) l.unshift({ id: 'me', name: t('我（当前查看者）'), email: '', user: null })
  const s = q.value.trim()
  return s ? l.map((m) => ({ m, s: Math.max(fuzzy(s, m.name), fuzzy(s, m.email) - 5) })).filter((x) => x.s >= 0).sort((a, b) => b.s - a.s).map((x) => x.m) : l
})
function pick(id: string) {
  const on = p.modelValue.includes(id)
  emit('update:modelValue', p.single ? (on ? [] : [id]) : on ? p.modelValue.filter((x) => x !== id) : [...p.modelValue, id])
  q.value = ''
  if (p.single) emit('done')
}
function key(e: KeyboardEvent) {
  if (e.isComposing) return
  const n = list.value.length
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { e.preventDefault(); at.value = n ? (at.value + (e.key === 'ArrowDown' ? 1 : -1) + n) % n : 0 } else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); const m = list.value[at.value]; if (m) pick(m.id) } else if (e.key === 'Backspace' && !q.value) emit('update:modelValue', p.modelValue.slice(0, -1)); else if (e.key === 'Tab') { e.preventDefault(); emit('done') }
}
</script>

<template>
  <div>
    <div class="top"><span v-for="u in modelValue" :key="u" class="tag"><Avatar v-if="u !== 'me'" :user="member(u) ?? { id: u, name: '?' }" :size="15" /><span>{{ u === 'me' ? t('我') : (member(u)?.name ?? t('已离开的成员')) }}</span><button :aria-label="t('移除')" @click="pick(u)"><X :size="12" /></button></span><input ref="input" v-model="q" autofocus :placeholder="modelValue.length ? '' : t('搜索成员')" @keydown="key" @input="at = 0"></div>
    <div class="list scroll"><button v-for="(m, i) in list" :key="m.id" class="o" :class="{ at: at === i }" @pointermove="at = i" @click="pick(m.id)"><Avatar v-if="m.user" :user="m.user" :size="22" /><span class="ellipsis grow">{{ m.name }}<small v-if="isMe(m.id)" class="dimmer"> · {{ t('我') }}</small></span><Check v-if="modelValue.includes(m.id)" :size="14" /></button><div v-if="!list.length" class="hint" style="padding: 10px">{{ t('没有找到成员') }}</div></div>
  </div>
</template>

<style scoped>
.top { display: flex; flex-wrap: wrap; align-items: center; gap: 5px; padding: 8px 10px; background: var(--bg-soft); border-bottom: 1px solid var(--line); }
.top input { flex: 1; min-width: 90px; border: 0; background: none; height: 22px; }
.top .tag button { display: grid; opacity: .6; }
.list { padding: 5px; max-height: 280px; }
.o { display: flex; align-items: center; gap: 8px; width: 100%; height: 32px; padding: 0 8px; border-radius: var(--r-2); }
.o.at { background: var(--bg-hover); }
</style>
