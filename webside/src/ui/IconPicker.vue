<script setup lang="ts">
import { Plus, Shuffle, Trash2, Upload } from '@lucide/vue'
import { computed, onMounted, ref, shallowRef, watch } from 'vue'
import { locale, t } from '@/lib/i18n'
import { pickFiles } from '@/lib/util'
import { findEmojis, isCustom } from '@/store/emojis'
import { uploadFile } from '@/store/files'
import { ws } from '@/store/records'
import { panels, toastError, type Anchor } from '@/store/ui'
import PageIcon from './PageIcon.vue'
import Popover from './Popover.vue'
import { vTip } from './floating'
import { loadLucide, lucide } from './lucide'

const p = defineProps<{ anchor: Anchor; current?: string | null; emojiOnly?: boolean; pageId?: string }>()
const emit = defineEmits<{ close: []; pick: [icon: string | null] }>()
interface E { u: string; l: string; k: string; g: number }
const tab = ref<'emoji' | 'icon'>(p.current?.startsWith('lucide:') ? 'icon' : 'emoji')
const q = ref(''), color = ref(p.current?.startsWith('lucide:') ? (p.current.split(':')[2] ?? '') : ''), all = shallowRef<E[]>([]), hoverName = ref('')
const recent = ref<string[]>(JSON.parse(localStorage.getItem('gotion:emoji') ?? '[]'))
const GROUPS = computed(() => [t('表情'), t('人物'), t('组件'), t('动物与自然'), t('食物'), t('旅行'), t('活动'), t('物品'), t('符号'), t('旗帜')])
const COLORS = ['', 'gray', 'brown', 'orange', 'yellow', 'green', 'blue', 'purple', 'pink', 'red']
const input = ref<HTMLInputElement | null>(null)
const show = (v: 'emoji' | 'icon') => { tab.value = v; input.value?.focus() }
/** 系统字体里还没有的新表情会画成方框（近几年的新表情都排在这几段编码里）。方框跟随填充色，真表情自带颜色 */
function drawable(list: E[]) {
  const c = document.createElement('canvas').getContext('2d', { willReadFrequently: true })
  if (!c) return list
  c.font = '16px "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif'
  c.textBaseline = 'top'
  c.fillStyle = '#f0f'
  return list.filter((e) => {
    if (!/[\u{1f6d5}-\u{1f6df}\u{1fa70}-\u{1faff}]/u.test(e.u)) return true
    c.clearRect(0, 0, 32, 32)
    c.fillText(e.u, 4, 4)
    const px = c.getImageData(0, 0, 32, 32).data
    for (let i = 0; i < px.length; i += 4) if (px[i + 3]! > 200 && px[i + 1]! > 40) return true
    return false
  })
}
onMounted(async () => {
  const load = { zh: () => import('emojibase-data/zh/compact.json'), ja: () => import('emojibase-data/ja/compact.json'), en: () => import('emojibase-data/en/compact.json') }
  const en = locale.value === 'en' ? null : (await load.en()).default as any[]
  const raw = (await load[locale.value]()).default as any[]
  const alt = new Map(en?.map((e) => [e.hexcode, `${e.label} ${(e.tags ?? []).join(' ')}`]))
  all.value = drawable(raw.filter((e) => e.group !== undefined && e.group !== 2).map((e) => ({ u: e.unicode, l: e.label, k: `${e.label} ${(e.tags ?? []).join(' ')} ${alt.get(e.hexcode) ?? ''}`.toLowerCase(), g: e.group })))
})
/** 别的工作区的表情、已经删掉的表情不再列出 */
const usable = computed(() => recent.value.filter((u) => !isCustom(u) || ws.emojis.some((e) => e.url === u)))
const custom = computed(() => findEmojis(q.value).map((e) => ({ u: e.url, l: e.name, k: '', g: -2 })))
const groups = computed(() => {
  const s = q.value.trim().toLowerCase()
  if (s) return [{ name: t('搜索结果'), items: [...custom.value, ...all.value.filter((e) => s.split(/\s+/).every((w) => e.k.includes(w))).slice(0, 180)] }]
  const out = GROUPS.value.map((name, g) => ({ name, items: all.value.filter((e) => e.g === g) })).filter((g) => g.items.length)
  if (custom.value.length) out.unshift({ name: t('自定义'), items: custom.value })
  return usable.value.length ? [{ name: t('最近使用'), items: usable.value.map((u) => ({ u, l: '', k: '', g: -1 })) }, ...out] : out
})
watch(tab, (v) => { if (v === 'icon') void loadLucide() }, { immediate: true })
const iconNames = computed(() => lucide.value?.words ?? [])
const iconList = computed(() => { const s = q.value.trim().toLowerCase().replace(/[\s-]+/g, ''); return iconNames.value.filter(([, w]) => !s || w.includes(s)).slice(0, s ? 240 : 320).map(([n]) => n) })
function choose(u: string) {
  if (!u.startsWith('lucide:') && (!isCustom(u) || ws.emojis.some((e) => e.url === u))) { recent.value = [u, ...recent.value.filter((x) => x !== u)].slice(0, 18); localStorage.setItem('gotion:emoji', JSON.stringify(recent.value)) }
  emit('pick', u)
  emit('close')
}
function random() { if (tab.value === 'icon') iconNames.value.length && choose(`lucide:${iconNames.value[Math.floor(Math.random() * iconNames.value.length)]![0]}:${COLORS[1 + Math.floor(Math.random() * 9)]}`); else { const e = all.value[Math.floor(Math.random() * all.value.length)]; if (e) choose(e.u) } }
async function upload() {
  const [f] = await pickFiles('image/*')
  if (!f) return
  try { choose((await uploadFile(f, p.pageId)).url) } catch (e) { toastError(e) }
}
</script>

<template>
  <Popover :anchor="anchor" :width="356" @close="emit('close')">
    <div v-if="!emojiOnly" class="tabs">
      <button :class="{ on: tab === 'emoji' }" @click="show('emoji')">Emoji</button><button :class="{ on: tab === 'icon' }" @click="show('icon')">{{ t('图标') }}</button><button @click="upload"><Upload :size="14" />{{ t('上传') }}</button>
      <span class="grow" /><button v-if="current" class="rm" @click="emit('pick', null); emit('close')"><Trash2 :size="14" />{{ t('移除') }}</button>
    </div>
    <div class="bar"><input ref="input" v-model="q" class="input sm" :placeholder="t('搜索…')" autofocus><button v-tip="t('随机')" class="icon-btn" @click="random"><Shuffle :size="15" /></button></div>
    <div v-if="tab === 'icon'" class="colors"><button v-for="c in COLORS" :key="c" :class="{ on: color === c }" :style="{ '--c': c ? `var(--c-${c})` : 'var(--fg)' }" :aria-label="c || 'default'" @click="color = c" /></div>
    <div class="body scroll">
      <template v-if="tab === 'emoji'">
        <section v-for="g in groups" :key="g.name" class="group"><h4>{{ g.name }}</h4><div class="grid"><button v-for="e in g.items" :key="e.u" class="em" :title="e.l" @click="choose(e.u)"><PageIcon v-if="isCustom(e.u)" :icon="e.u" :size="24" class="cu" /><template v-else>{{ e.u }}</template></button></div></section>
        <button v-if="ws.info && ws.info.role !== 'guest'" class="add" @click="panels.settings = 'emojis'; emit('close')"><Plus :size="14" />{{ t('添加自定义表情') }}</button>
        <div v-if="!all.length" class="empty"><span class="spinner" /></div>
      </template>
      <div v-else class="grid ic"><button v-for="n in iconList" :key="n" :title="n" @click="choose(`lucide:${n}${color ? ':' + color : ''}`)" @pointerenter="hoverName = n"><component :is="lucide!.comps[n]" :size="19" :stroke-width="1.8" :style="{ color: color ? `var(--c-${color})` : undefined }" /></button></div>
    </div>
  </Popover>
</template>

<style scoped>
.tabs { display: flex; gap: 2px; padding: 8px 10px 0; }
.tabs button { display: flex; align-items: center; gap: 5px; padding: 4px 8px; border-radius: var(--r-2); color: var(--fg-2); font-size: 13px; font-weight: 500; }
.tabs button:hover { background: var(--bg-hover); }
.tabs .on { color: var(--fg); background: var(--bg-active); }
.tabs .rm { color: var(--fg-3); }
.bar { display: flex; gap: 6px; padding: 8px 10px; }
.colors { display: flex; gap: 7px; padding: 2px 12px 8px; }
.colors button { width: 18px; height: 18px; border-radius: 50%; background: var(--c); }
.colors .on { box-shadow: 0 0 0 2px var(--bg-raise), 0 0 0 4px var(--c); }
.body { height: 296px; padding: 0 10px 10px; }
.group { content-visibility: auto; contain-intrinsic-size: 336px 320px; }
h4 { font-size: 12px; font-weight: 600; color: var(--fg-3); padding: 6px 2px 4px; }
.grid { display: grid; grid-template-columns: repeat(10, 1fr); }
.grid button { height: 33px; display: grid; place-items: center; border-radius: var(--r-2); }
.grid button:hover { background: var(--bg-hover); }
.em { font: 21px/1 "Apple Color Emoji", "Segoe UI Emoji", "Noto Color Emoji", sans-serif; }
.cu :deep(img) { object-fit: contain; }
.add { display: flex; align-items: center; gap: 6px; width: 100%; height: 32px; padding: 0 6px; margin-top: 6px; border-radius: var(--r-2); color: var(--fg-2); }
.add:hover { background: var(--bg-hover); }
.ic { padding-top: 4px; }
</style>
