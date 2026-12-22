<script setup lang="ts">
/** 页脚：正文没有引用到的子页面（保证删掉链接后子页面不会「失踪」）+ 谁链接到了这里（正文、表格里的链接都算），按来源的表归组。 */
import { Link2 } from '@lucide/vue'
import { computed, onUnmounted, ref, watch } from 'vue'
import { get } from '@/lib/api'
import { t } from '@/lib/i18n'
import { hoverCard } from '@/editor/hovercard'
import { clickMode, openPage, peek } from '@/store/nav'
import { kids } from '@/store/records'
import { onMessage } from '@/store/socket'
import { page, pageTitle } from '@/store/workspace'
import type { Page } from '@/types'
import PageIcon from '@/ui/PageIcon.vue'

const p = defineProps<{ id: string; referenced: Set<string> | null; count: number }>()
const loose = computed(() => (p.referenced ? kids(p.id).filter((c) => !p.referenced!.has(c.id)) : []))
interface Link { page: Page; via: string[] }
const open = ref(true), links = ref<Link[] | null>(null)
async function load() { const id = p.id, r = await get(`/pages/${id}/backlinks`).catch(() => null); if (id === p.id && r) links.value = r }
watch(() => [p.id, p.count] as const, ([id, n], old) => { if (id !== old?.[0]) links.value = null; if (n) void load() }, { immediate: true })
const total = computed(() => links.value?.length ?? p.count)
onUnmounted(onMessage((m) => { if (m.type === 'links' && m.targets.includes(p.id)) void load() }))
const groups = computed(() => {
  const by = new Map<string, { id: string; name: string; icon?: string | null; list: Link[] }>()
  for (const x of links.value ?? []) {
    const k = x.page.db_id ?? '', up = k ? page(k) : null
    if (!by.has(k)) by.set(k, { id: k, name: k ? pageTitle(up) : t('页面'), icon: up?.icon, list: [] })
    by.get(k)!.list.push(x)
  }
  return [...by.values()].sort((a, b) => Number(!a.id) - Number(!b.id))
})
const go = (id: string, e: MouseEvent) => openPage(id, clickMode(e, peek.value ? peek.value.as : 'full'))
</script>

<template>
  <div class="foot no-print">
    <section v-if="loose.length"><h3>{{ t('子页面') }}</h3><button v-for="c in loose" :key="c.id" class="line" @click="go(c.id, $event)"><PageIcon :icon="c.icon" :kind="c.kind" :size="18" /><span class="ellipsis">{{ pageTitle(c) }}</span></button></section>
    <section v-if="total">
      <button class="tog" :aria-expanded="open" @click="open = !open"><Link2 :size="15" />{{ t('{n} 处链接到这里', { n: total }) }}</button>
      <template v-if="open"><div v-for="g in groups" :key="g.id"><h4><PageIcon v-if="g.id" :icon="g.icon" kind="database" :size="14" />{{ g.name }}</h4><button v-for="x in g.list" :key="x.page.id" class="line" @click="go(x.page.id, $event)" @pointerenter="hoverCard(x.page.id, $event)" @pointerleave="hoverCard('')"><PageIcon :icon="x.page.icon" :kind="x.page.kind" :size="18" /><span class="ellipsis">{{ pageTitle(x.page) }}</span><small v-if="x.via.length" class="dimmer ellipsis">{{ x.via.join('、') }}</small></button></div></template>
    </section>
  </div>
</template>

<style scoped>
.foot { font: 14px var(--font); margin-top: 28px; }
section { border-top: 1px solid var(--line); padding: 12px 0; }
h3 { font-size: 12px; font-weight: 600; color: var(--fg-3); margin-bottom: 4px; }
h4 { display: flex; align-items: center; gap: 6px; margin: 10px 0 2px; font-size: 12px; font-weight: 600; color: var(--fg-3); }
.line small { margin-left: auto; flex: none; max-width: 40%; font-size: 12px; font-weight: 400; }
.line { display: flex; align-items: center; gap: 8px; width: 100%; padding: 5px 8px; margin-left: -8px; border-radius: var(--r-2); font-weight: 500; }
.line:hover { background: var(--bg-hover); }
.tog { display: flex; align-items: center; gap: 7px; color: var(--fg-3); }
.tog:hover { color: var(--fg); }
</style>
