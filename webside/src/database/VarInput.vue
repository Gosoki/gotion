<script setup lang="ts">
/** 可以插入变量的文字输入：{{属性名}} 会在执行时换成触发条目的内容。 */
import { Braces } from '@lucide/vue'
import { nextTick, ref } from 'vue'
import { t } from '@/lib/i18n'
import { openMenu } from '@/store/ui'

const p = defineProps<{ modelValue?: string; vars: string[]; placeholder?: string }>()
const emit = defineEmits<{ 'update:modelValue': [v: string] }>()
const el = ref<HTMLInputElement | null>(null)
const menu = (e: MouseEvent) => openMenu(e, [{ title: t('插入变量') }, ...p.vars.map((v) => ({ label: v === 'title' ? t('标题') : v, hint: v.startsWith('body') ? 'JSON' : undefined, run: () => insert(v) }))], { search: p.vars.length > 8, placement: 'bottom-end' })
function insert(v: string) {
  const x = el.value!, a = x.selectionStart ?? x.value.length, b = x.selectionEnd ?? a, s = `{{${v}}}`
  emit('update:modelValue', x.value.slice(0, a) + s + x.value.slice(b))
  void nextTick(() => { x.focus(); x.setSelectionRange(a + s.length, a + s.length) })
}
</script>

<template><span class="vi"><input ref="el" class="input sm" :value="modelValue ?? ''" :placeholder="placeholder" @change="emit('update:modelValue', ($event.target as HTMLInputElement).value)"><button v-if="vars.length" v-tip="t('插入变量')" class="icon-btn sm" :aria-label="t('插入变量')" @click="menu"><Braces :size="13" /></button></span></template>

<style scoped>
.vi { position: relative; display: block; width: 100%; min-width: 0; } .vi .input { width: 100%; padding-right: 30px; } .vi .icon-btn { position: absolute; right: 3px; top: 50%; translate: 0 -50%; }
</style>
