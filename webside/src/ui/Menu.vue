<script setup lang="ts">
/** 数据驱动菜单：键盘导航、输入过滤、子菜单、勾选与开关。通过 openMenu() 命令式打开。 */
import type { Placement } from '@floating-ui/dom'
import { Check, ChevronRight } from '@lucide/vue'
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { fuzzy } from '@/lib/util'
import type { Anchor, MenuItem } from '@/store/ui'
import PageIcon from './PageIcon.vue'
import Popover from './Popover.vue'

const p = defineProps<{ anchor: Anchor; items: () => MenuItem[]; placement?: string; search?: boolean | string; width?: number; sub?: boolean }>()
const emit = defineEmits<{ close: []; closeAll: [] }>()
const q = ref(''), at = ref(-1), root = ref<HTMLElement | null>(null)
const sub = ref<{ index: number; el: Element } | null>(null)
const list = computed(() => {
  const all = p.items().filter(Boolean)
  if (!q.value.trim()) return all
  return all.filter((x) => x.label && !x.title).map((x) => ({ x, s: fuzzy(q.value.trim(), x.label!) })).filter((o) => o.s >= 0).sort((a, b) => b.s - a.s).map((o) => o.x)
})
const usable = (i: number) => { const x = list.value[i]; return !!x && !x.divider && !x.title && !x.disabled }
watch(q, () => { at.value = list.value.findIndex((_, i) => usable(i)) })
onMounted(() => { if (p.search) at.value = list.value.findIndex((_, i) => usable(i)) })

function move(d: number) {
  const n = list.value.length
  let i = at.value
  for (let k = 0; k < n; k++) { i = (i + d + n) % n; if (usable(i)) break }
  at.value = i
  void nextTick(() => root.value?.querySelector('.item.at')?.scrollIntoView({ block: 'nearest' }))
}
const elOf = (i: number) => root.value?.querySelector(`[data-i="${i}"]`)
function pick(i: number, e: Event) {
  const x = list.value[i]
  if (!usable(i) || !x) return
  if (x.children) { openSub(i); return }
  x.run?.(e)
  if (!x.toggle && !x.keep) emit('closeAll')
}
function openSub(i: number) { const el = elOf(i); if (el && list.value[i]?.children) sub.value = { index: i, el } }
let hover: ReturnType<typeof setTimeout> | undefined
function enter(i: number) {
  at.value = usable(i) ? i : -1
  clearTimeout(hover)
  hover = setTimeout(() => { if (sub.value?.index === i) return; sub.value = null; if (list.value[i]?.children && usable(i)) openSub(i) }, 110)
}
function key(e: KeyboardEvent) {
  if (sub.value || e.isComposing) return
  if (e.key === 'ArrowDown') { e.preventDefault(); move(1) }
  else if (e.key === 'ArrowUp') { e.preventDefault(); move(-1) }
  else if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); pick(at.value, e) }
  else if (e.key === 'ArrowRight' && list.value[at.value]?.children && !q.value) { e.preventDefault(); openSub(at.value) }
  else if (e.key === 'ArrowLeft' && p.sub && !q.value) { e.preventDefault(); emit('close') }
}
addEventListener('keydown', key, true)
onBeforeUnmount(() => { removeEventListener('keydown', key, true); clearTimeout(hover) })
const childItems = computed(() => { const c = sub.value && list.value[sub.value.index]?.children; return typeof c === 'function' ? c : () => c || [] })
</script>

<template>
  <Popover :anchor="anchor" :placement="(placement as Placement) ?? 'bottom-start'" :width="width ?? 232" :gap="sub ? 2 : 4" @close="emit('close')">
    <div v-if="search" class="find"><input v-model="q" class="input sm" :placeholder="typeof search === 'string' ? search : t('搜索…')" autofocus></div>
    <div ref="root" class="list scroll" role="menu">
      <template v-for="(x, i) in list" :key="x.key ?? i">
        <div v-if="x.divider" class="divider" />
        <div v-else-if="x.title" class="title">{{ x.title }}</div>
        <button v-else class="item" :class="{ at: at === i, danger: x.danger, off: x.disabled, tall: x.desc }" :data-i="i" :role="x.checked !== undefined ? 'menuitemcheckbox' : 'menuitem'" :aria-checked="x.checked" :aria-disabled="x.disabled" tabindex="-1" @pointermove="at !== i && enter(i)" @click="pick(i, $event)">
          <span v-if="x.color" class="swatch" :style="{ background: x.color }" />
          <component :is="x.icon" v-if="x.icon" :size="16" :stroke-width="1.8" class="ic" />
          <PageIcon v-else-if="x.emoji !== undefined" :icon="x.emoji" :size="16" />
          <span class="text"><span class="ellipsis">{{ x.label }}</span><small v-if="x.desc">{{ x.desc }}</small></span>
          <span v-if="x.hint" class="kbd">{{ x.hint }}</span>
          <span v-if="x.toggle" class="switch" :class="{ on: x.checked }" />
          <Check v-else-if="x.checked" :size="15" class="ck" />
          <ChevronRight v-if="x.children" :size="14" class="dimmer" />
        </button>
      </template>
      <div v-if="!list.length" class="none">{{ t('没有匹配项') }}</div>
    </div>
    <Menu v-if="sub && sub !== null" :key="sub.index" :anchor="sub.el" :items="childItems" placement="right-start" sub :search="childItems().length > 9" @close="sub = null" @close-all="emit('closeAll')" />
  </Popover>
</template>

<style scoped>
.find { padding: 8px 8px 2px; }
.list { padding: 5px; }
.title { padding: 7px 9px 3px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.item { display: flex; align-items: center; gap: 9px; width: 100%; min-height: 30px; padding: 4px 9px; border-radius: var(--r-2); outline: none; }
.item.at { background: var(--bg-hover); }
.item.danger.at { background: var(--danger-soft); color: var(--danger); }
.item.off { opacity: .42; cursor: default; }
.ic { color: var(--fg-2); }
.danger .ic { color: inherit; }
.text { flex: 1; min-width: 0; display: flex; flex-direction: column; }
.text small { color: var(--fg-3); font-size: 12px; line-height: 1.35; white-space: normal; }
.tall { padding-block: 6px; }
.swatch { width: 16px; height: 16px; border-radius: 4px; border: 1px solid var(--line); flex: none; }
.ck { color: var(--accent-text); }
.none { padding: 14px; text-align: center; color: var(--fg-3); }
@media (max-width: 760px) { .item { min-height: 40px; } }
</style>
