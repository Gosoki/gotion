<script setup lang="ts">
/** 任何地方按 ⌘⌥N 都能记一条，记完留着接着记，Esc 关掉回到原来的地方。 */
import { t } from '@/lib/i18n'
import Dialog from '@/ui/Dialog.vue'
import CaptureBox from './CaptureBox.vue'

const emit = defineEmits<{ close: [] }>()
</script>

<template>
  <Dialog bare :title="t('随手记')" :width="620" @close="emit('close')"><CaptureBox focus @leave="emit('close')" /></Dialog>
</template>
