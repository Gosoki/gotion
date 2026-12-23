<script setup lang="ts">
/** 图片 / 视频 / 音频 / 文件：上传进度、拖拽调宽、对齐、说明、灯箱。 */
import { nodeViewProps, NodeViewWrapper } from '@tiptap/vue-3'
import { AlignCenter, AlignLeft, AlignRight, AudioLines, Captions, Crop as CropIcon, Download, FileText, Maximize2, Replace, Trash2 } from '@lucide/vue'
import { computed, defineAsyncComponent, nextTick, ref } from 'vue'
import { t } from '@/lib/i18n'
import { download, fileSize, pickFiles } from '@/lib/util'
import { thumb } from '@/store/files'
import { useCtx } from '../context'
import { cropStyle, readCrop } from '../crop'
import { lightbox } from '../lightbox'
import { run, uploads } from '../uploads'
import { session } from '@/store/session'
import { transcribe, transcribing } from '@/ai/recorder'

const CropDialog = defineAsyncComponent(() => import('../CropDialog.vue'))
const p = defineProps(nodeViewProps), ctx = useCtx()
const a = computed(() => p.node.attrs), type = computed(() => p.node.type.name), up = computed(() => uploads.get(a.value.id))
const src = computed(() => up.value?.preview ?? a.value.src ?? ''), edit = computed(() => p.editor.isEditable)
const box = ref<HTMLElement | null>(null), w = ref<number | null>(null), cap = ref(false), capEl = ref<HTMLElement | null>(null), broken = ref(false)
const width = computed(() => w.value ?? a.value.width)
const crop = computed(() => (up.value ? null : readCrop(a.value.crop))), cropping = ref(false)
function resize(e: PointerEvent, side: 1 | -1) {
  const el = box.value!, full = el.parentElement!.clientWidth, w0 = el.offsetWidth, x0 = e.clientX, k = a.value.align ? 1 : 2
  const move = (m: PointerEvent) => { w.value = Math.round(Math.min(100, Math.max(12, ((w0 + (m.clientX - x0) * side * k) / full) * 100))) }
  const done = () => { removeEventListener('pointermove', move); removeEventListener('pointerup', done); if (w.value) p.updateAttributes({ width: w.value >= 99 ? null : w.value }); w.value = null }
  addEventListener('pointermove', move)
  addEventListener('pointerup', done)
}
async function replace() { const [f] = await pickFiles(type.value === 'file' ? '' : `${type.value}/*`); if (f) await run(p.editor, f, a.value.id, ctx.pageId) }
async function caption() { cap.value = true; await nextTick(); capEl.value?.focus() }
const saveCap = () => { const s = capEl.value?.textContent?.trim() ?? ''; cap.value = false; if (s !== (a.value.caption ?? '')) p.updateAttributes({ caption: s || null }) }
const open = () => { if (type.value === 'image' && a.value.src) lightbox.value = { src: a.value.src, name: a.value.caption ?? a.value.name ?? '' } }
const align = (v: string | null) => p.updateAttributes({ align: v })
</script>

<template>
  <NodeViewWrapper class="media" :class="[type, a.align, { sel: selected }]" :data-id="a.id">
    <div v-if="type === 'file' || (!src && !up)" class="mfile" contenteditable="false">
      <a v-if="a.src" class="fbox" :href="a.src + '?download=1'" data-own-link @click.prevent="download(a.src + '?download=1')"><FileText :size="19" :stroke-width="1.7" /><span class="ellipsis">{{ a.name ?? t('文件') }}</span><small v-if="a.size">{{ fileSize(a.size) }}</small></a>
      <span v-else class="fbox off"><FileText :size="19" :stroke-width="1.7" /><span class="ellipsis">{{ up ? t('正在上传 {name}', { name: up.name }) : a.name ? t('等待对方上传「{name}」', { name: a.name }) : t('空文件') }}</span><button v-if="edit && !up" class="btn sm" @click="replace">{{ t('选择文件') }}</button></span>
      <i v-if="up" class="prog" :style="{ width: up.progress * 100 + '%' }" />
    </div>
    <div v-else ref="box" class="mbox" contenteditable="false" :style="{ width: type === 'audio' ? '100%' : width ? width + '%' : crop ? crop.px + 'px' : undefined }">
      <div v-if="type === 'image' && !broken && crop" class="mcrop" :style="{ aspectRatio: crop.r }"><img :src="thumb(src, 1200 / crop.w)" :alt="a.caption ?? a.name ?? ''" loading="lazy" draggable="false" :style="cropStyle(crop)" @dblclick="open" @click="!edit && open()" @error="broken = true"></div>
      <img v-else-if="type === 'image' && !broken" :src="up?.preview ?? thumb(src, 1200)" :alt="a.caption ?? a.name ?? ''" loading="lazy" draggable="false" @dblclick="open" @click="!edit && open()" @error="broken = true">
      <div v-else-if="type === 'image'" class="fbox off">{{ t('图片无法显示') }}</div>
      <video v-else-if="type === 'video'" :src="src" controls preload="metadata" />
      <audio v-else-if="type === 'audio'" :src="src" controls preload="metadata" />
      <div v-if="transcribing.has(a.src)" class="mstt"><span class="spinner" />{{ t('正在转成文字，长录音要等一会儿…') }}</div>
      <div v-if="up" class="mup"><i :style="{ width: up.progress * 100 + '%' }" /></div>
      <template v-if="edit && type !== 'audio' && !up"><span class="rz l" @pointerdown.prevent.stop="resize($event, -1)" /><span class="rz r" @pointerdown.prevent.stop="resize($event, 1)" /></template>
      <div class="mtools">
        <button v-if="edit && session.stt && (type === 'audio' || type === 'video') && a.src?.startsWith('/api/files/')" v-tip:top="t('转成文字')" :disabled="transcribing.has(a.src)" @click="transcribe(editor, a.name ?? '', a.src)"><AudioLines :size="15" /></button>
        <template v-if="edit"><button v-for="x in ([[AlignLeft, 'left', t('左对齐')], [AlignCenter, null, t('居中')], [AlignRight, 'right', t('右对齐')]] as const)" :key="x[2]" v-tip:top="x[2]" :class="{ on: (a.align ?? null) === x[1] }" @click="align(x[1])"><component :is="x[0]" :size="15" /></button><button v-tip:top="t('说明文字')" @click="caption"><Captions :size="15" /></button><button v-if="type === 'image' && a.src && !up && !broken" v-tip:top="t('裁剪')" :class="{ on: crop }" @click="cropping = true"><CropIcon :size="15" /></button><button v-tip:top="t('替换')" @click="replace"><Replace :size="15" /></button></template>
        <button v-if="a.src" v-tip:top="t('下载')" @click="download(a.src + (a.src.startsWith('/') ? '?download=1' : ''))"><Download :size="15" /></button><button v-if="type === 'image'" v-tip:top="t('全屏查看')" @click="open"><Maximize2 :size="15" /></button><button v-if="edit" v-tip:top="t('删除')" @click="deleteNode"><Trash2 :size="15" /></button>
      </div>
    </div>
    <figcaption v-if="a.caption || cap" ref="capEl" :contenteditable="edit ? 'plaintext-only' : 'false'" :data-ph="t('写一句说明…')" @blur="saveCap" @keydown.enter="!$event.isComposing && ($event.preventDefault(), capEl?.blur())" @keydown.stop>{{ a.caption }}</figcaption>
    <CropDialog v-if="cropping" :src="src" :crop="a.crop" @close="cropping = false" @done="cropping = false; updateAttributes({ crop: $event })" />
  </NodeViewWrapper>
</template>
