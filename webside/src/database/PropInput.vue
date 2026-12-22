<script setup lang="ts">
/** 表单里的属性值输入：筛选以外需要「填一个值」的地方都用它（批量编辑、自动化、模板预填）。 */
import { ChevronDown } from '@lucide/vue'
import { computed, ref } from 'vue'
import { t } from '@/lib/i18n'
import type { Page, Prop } from '@/types'
import Popover from '@/ui/Popover.vue'
import Cell from './Cell.vue'
import ValueEditor from './ValueEditor.vue'
import { parseNumber } from './values'

const p = defineProps<{ prop: Prop; modelValue: any; dynamic?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [v: any] }>()
const at = ref<Element | null>(null)
const TEXT = ['title', 'text', 'url', 'email', 'phone', 'number']
const specials = computed<[string, string][]>(() => (!p.dynamic ? [] : p.prop.type === 'date' ? [['$today', t('触发当天')], ['$now', t('触发时刻')]] : p.prop.type === 'person' ? [['$actor', t('触发者')]] : []))
const special = computed(() => specials.value.find((s) => s[0] === p.modelValue)?.[1])
const fake = computed(() => ({ id: '', title: '', props: { [p.prop.id]: special.value ? null : p.modelValue }, created_at: 0, updated_at: 0 }) as unknown as Page)
const has = computed(() => p.modelValue !== undefined && p.modelValue !== null && p.modelValue !== '' && !(Array.isArray(p.modelValue) && !p.modelValue.length))
</script>

<template>
  <input v-if="TEXT.includes(prop.type)" class="input sm" :value="modelValue ?? ''" :inputmode="prop.type === 'number' ? 'decimal' : undefined" :placeholder="t('留空')" @change="emit('update:modelValue', prop.type === 'number' ? parseNumber(($event.target as HTMLInputElement).value) : ($event.target as HTMLInputElement).value)">
  <button v-else-if="prop.type === 'checkbox'" class="switch" role="switch" :aria-checked="!!modelValue" :class="{ on: modelValue }" @click="emit('update:modelValue', !modelValue)" />
  <template v-else>
    <button class="input sm pick" @click="at = $event.currentTarget as Element"><span v-if="special">{{ special }}</span><Cell v-else-if="has" :row="fake" :prop="prop" /><span v-else class="dimmer">{{ t('选择…') }}</span><ChevronDown :size="13" class="dimmer end" /></button>
    <Popover v-if="at" :anchor="at" :width="280" @close="at = null">
      <div v-if="specials.length" class="sp"><button v-for="s in specials" :key="s[0]" class="btn sm" :class="{ primary: modelValue === s[0] }" @click="emit('update:modelValue', s[0]); at = null">{{ s[1] }}</button></div>
      <ValueEditor :prop="prop" :value="special ? null : modelValue" row-id="" @change="emit('update:modelValue', $event)" @done="at = null" />
    </Popover>
  </template>
</template>

<style scoped>
.pick { display: flex; align-items: center; gap: 6px; text-align: left; overflow: hidden; }
.end { margin-left: auto; }
.sp { display: flex; gap: 6px; padding: 8px; border-bottom: 1px solid var(--line); }
</style>
