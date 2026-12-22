<script setup lang="ts">
import { ref } from 'vue'
import { t } from '@/lib/i18n'
import { pickFiles } from '@/lib/util'
import { uploadFile } from '@/store/files'
import { toastError, type Anchor } from '@/store/ui'
import Popover from '@/ui/Popover.vue'
import { COVERS } from './covers'

const p = defineProps<{ anchor: Anchor; pageId: string; current?: string }>()
const emit = defineEmits<{ close: []; pick: [c: string | null] }>()
const url = ref(''), busy = ref(false)
async function up() {
  const [f] = await pickFiles('image/*')
  if (!f) return
  busy.value = true
  try { emit('pick', (await uploadFile(f, p.pageId)).url); emit('close') } catch (e) { toastError(e) } finally { busy.value = false }
}
</script>

<template>
  <Popover :anchor="anchor" :width="340" pad placement="bottom-end" :autofocus="false" @close="emit('close')">
    <div class="col">
      <div class="grid"><button v-for="(bg, k) in COVERS" :key="k" :style="{ background: bg }" :class="{ on: current === k }" :aria-label="k" @click="emit('pick', k)" /></div>
      <form class="row" @submit.prevent="url.trim() && (emit('pick', url.trim()), emit('close'))"><input v-model="url" class="input sm" type="url" :placeholder="t('粘贴图片链接')"><button class="btn sm">{{ t('使用') }}</button></form>
      <div class="row"><button class="btn sm grow" :disabled="busy" @click="up">{{ busy ? t('上传中…') : t('上传图片') }}</button><button v-if="current" class="btn sm danger" @click="emit('pick', null); emit('close')">{{ t('移除') }}</button></div>
    </div>
  </Popover>
</template>

<style scoped>
.grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
.grid button { height: 44px; border-radius: var(--r-2); border: 1px solid var(--line); }
.grid .on { box-shadow: 0 0 0 2px var(--accent); }
</style>
