<script setup lang="ts">
/** 自由链接的候选列表：所有表、所有页面里搜，没有就当场新建。键盘由外层输入框转交（key）。 */
import { FilePlus2, Plus } from '@lucide/vue'
import { computed, nextTick, ref, toRef, watch } from 'vue'
import { t } from '@/lib/i18n'
import { rec } from '@/store/records'
import { can } from '@/store/workspace'
import PageIcon from '@/ui/PageIcon.vue'
import { createLinked, newTargets, useLinkSearch } from './links'

const p = defineProps<{ q: string; self?: string; exclude?: string[]; linked?: string[]; soft?: boolean }>()
const emit = defineEmits<{ pick: [id: string, title: string] }>()
const { list, busy } = useLinkSearch(toRef(p, 'q'), { self: () => p.self, exclude: () => p.exclude ?? [] })
const at = ref(0), box = ref<HTMLElement | null>(null), s = computed(() => p.q.trim()), db = computed(() => rec.get(p.self ?? '')?.db_id ?? undefined)
const makes = computed(() => {
  if (!s.value) return []
  const out = newTargets(db.value, p.linked).map((x) => ({ key: x.id, icon: Plus, label: t('在「{name}」新建「{q}」', { name: x.label, q: s.value }), to: { db: x.id } as { db?: string; under?: string } }))
  if (p.self && can(p.self, 'content')) out.push({ key: 'page', icon: FilePlus2, label: t('新建页面「{q}」', { q: s.value }), to: { under: p.self } })
  return out
})
const n = computed(() => list.value.length + makes.value.length)
/** 按回车会不会选中这里的某一项；不会时不高亮，免得误导 */
const moved = ref(false), armed = computed(() => !p.soft || moved.value || (!!s.value && list.value.length > 0))
watch(() => p.q, () => { at.value = 0; waiting = moved.value = false })
function run(i: number) {
  const hit = list.value[i], make = makes.value[i - list.value.length]
  if (hit) emit('pick', hit.id, hit.title)
  else if (make) emit('pick', createLinked(s.value, make.to, db.value), s.value)
}
// 本地没有、服务器还没答复时按了回车：等结果出来再决定，免得重复新建一条已有的
let waiting = false
watch(busy, (b) => { if (!b && waiting) { waiting = false; run(0) } })
function key(e: KeyboardEvent): boolean {
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') { moved.value = true; at.value = n.value ? (at.value + (e.key === 'ArrowDown' ? 1 : -1) + n.value) % n.value : 0; void nextTick(() => box.value?.querySelector('.at')?.scrollIntoView({ block: 'nearest' })); return true }
  if (e.key === 'Enter' && !armed.value) return false
  if (e.key === 'Enter') { if (busy.value && !list.value.length) waiting = true; else run(at.value); return true }
  return false
}
defineExpose({ key, count: n, armed })
</script>

<template>
  <div ref="box" class="ll scroll">
    <button v-for="(x, i) in list" :key="x.id" class="o" :class="{ at: armed && at === i }" @pointermove="at = i; moved = true" @click="run(i)"><PageIcon :icon="x.icon" :kind="x.kind" :size="16" /><span class="ellipsis">{{ x.title }}</span><small v-if="x.from" class="ellipsis dimmer">{{ x.from }}</small></button>
    <i v-if="list.length && makes.length" class="hr" />
    <button v-for="(x, i) in makes" :key="x.key" class="o" :class="{ at: armed && at === list.length + i }" @pointermove="at = list.length + i; moved = true" @click="run(list.length + i)"><component :is="x.icon" :size="15" class="dimmer" /><span class="ellipsis">{{ x.label }}</span></button>
    <div v-if="!n" class="hint">{{ busy ? t('搜索中…') : t('没有找到') }}</div>
  </div>
</template>

<style scoped>
.ll { padding: 0 5px 5px; max-height: 320px; }
.o { display: flex; align-items: center; gap: 8px; width: 100%; min-height: 32px; padding: 0 8px; border-radius: var(--r-2); text-align: left; }
.o.at { background: var(--bg-hover); }
.o small { margin-left: auto; flex: none; max-width: 45%; font-size: 12px; }
.hr { display: block; height: 1px; margin: 5px 3px; background: var(--line); }
.hint { padding: 10px; }
</style>
