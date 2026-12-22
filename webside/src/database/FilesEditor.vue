<script setup lang="ts">
import { FileText, GripVertical, Link2, Trash2, Upload } from '@lucide/vue'
import { ref } from 'vue'
import { t } from '@/lib/i18n'
import { isUrl } from '@/lib/links'
import { fileSize, pickFiles } from '@/lib/util'
import { thumb, uploadFile } from '@/store/files'
import { toastError } from '@/store/ui'

type F = { name: string; url: string; mime?: string; size?: number }
const p = defineProps<{ modelValue: F[]; pageId: string; accept?: string }>()
const emit = defineEmits<{ 'update:modelValue': [v: F[]] }>()
const busy = ref(0), link = ref(''), over = ref(false), drag = ref(-1)
let cur: F[] = p.modelValue
async function add(files: File[]) {
  cur = p.modelValue
  busy.value += files.length
  await Promise.all(files.map(async (f) => { try { const r = await uploadFile(f, p.pageId); cur = [...cur, { name: r.name, url: r.url, mime: r.mime, size: r.size }]; emit('update:modelValue', cur) } catch (e) { toastError(e) } finally { busy.value-- } }))
}
function addLink() { const s = link.value.trim(); if (!isUrl(s)) return; emit('update:modelValue', [...p.modelValue, { name: decodeURIComponent(s.split(/[?#]/)[0]!.split('/').pop() || s), url: s }]); link.value = '' }
function paste(e: ClipboardEvent) { const f = [...(e.clipboardData?.files ?? [])]; if (f.length) { e.preventDefault(); void add(f) } }
function drop(e: DragEvent, i = -1) { over.value = false; const f = [...(e.dataTransfer?.files ?? [])]; if (f.length) void add(f); else if (drag.value >= 0 && i >= 0 && i !== drag.value) { const l = [...p.modelValue], [x] = l.splice(drag.value, 1); l.splice(i, 0, x!); emit('update:modelValue', l) } drag.value = -1 }
const isImg = (f: F) => f.mime?.startsWith('image/') || /\.(png|jpe?g|gif|webp|avif|svg)(\?|$)/i.test(f.url)
</script>

<template>
  <div class="fe" :class="{ over }" @paste="paste" @dragover.prevent="over = drag < 0" @dragleave="over = false" @drop.prevent="drop($event)">
    <div v-for="(f, i) in modelValue" :key="f.url + i" class="f" draggable="true" @dragstart="drag = i" @dragover.prevent @drop.prevent.stop="drop($event, i)"><GripVertical :size="13" class="dimmer" /><img v-if="isImg(f)" :src="thumb(f.url, 80)" alt=""><FileText v-else :size="20" class="dimmer" /><a :href="f.url" target="_blank" rel="noopener" class="grow ellipsis">{{ f.name || f.url }}</a><small class="dimmer">{{ f.size ? fileSize(f.size) : '' }}</small><button class="icon-btn sm" :aria-label="t('移除')" @click="emit('update:modelValue', modelValue.filter((_, j) => j !== i))"><Trash2 :size="14" /></button></div>
    <button class="btn" :disabled="busy > 0" @click="pickFiles(accept, true).then(add)"><span v-if="busy" class="spinner" /><Upload v-else :size="15" />{{ busy ? t('正在上传…') : t('上传文件，或拖到这里、直接粘贴') }}</button>
    <form class="row" @submit.prevent="addLink"><Link2 :size="15" class="dimmer" /><input v-model="link" class="input sm" :placeholder="t('粘贴链接后回车')"></form>
  </div>
</template>

<style scoped>
.fe { display: grid; gap: 7px; padding: 10px; border-radius: var(--r-3); }
.over { box-shadow: inset 0 0 0 2px var(--accent); }
.f { display: flex; align-items: center; gap: 8px; min-height: 32px; }
.f img { width: 32px; height: 32px; object-fit: cover; border-radius: 4px; }
</style>
