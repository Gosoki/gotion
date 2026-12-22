<script setup lang="ts">
import { Check } from '@lucide/vue'
import { ref } from 'vue'
import { t } from '@/lib/i18n'
import type { When } from './questions'
import { parseNumber } from './values'

export interface Question { id: string; type: string; name: string; description?: string; required?: boolean; long?: boolean; when?: When | null; options: { id: string; name: string; color?: string }[] }
const p = defineProps<{ q: Question; modelValue: any; error?: string; disabled?: boolean }>()
const emit = defineEmits<{ 'update:modelValue': [v: any] }>()
const timed = ref(false)
const flip = (id: string) => { const l: string[] = p.modelValue ?? []; emit('update:modelValue', l.includes(id) ? l.filter((x) => x !== id) : [...l, id]) }
const val = (e: Event) => (e.target as HTMLInputElement).value
</script>

<template>
  <div class="ff" :class="{ bad: error }">
    <label :for="'q-' + q.id">{{ q.name }}<i v-if="q.required" :aria-label="t('必填')">*</i></label>
    <p v-if="q.description" class="hint">{{ q.description }}</p>
    <textarea v-if="q.type === 'text' && q.long" :id="'q-' + q.id" class="input" rows="4" :disabled="disabled" :value="modelValue" @input="emit('update:modelValue', val($event))" />
    <div v-else-if="['select', 'status', 'multi_select'].includes(q.type)" class="opts" :role="q.type === 'multi_select' ? 'group' : 'radiogroup'"><button v-for="o in q.options" :key="o.id" type="button" class="o" :class="{ on: q.type === 'multi_select' ? modelValue?.includes(o.id) : modelValue === o.id }" :disabled="disabled" :role="q.type === 'multi_select' ? 'checkbox' : 'radio'" :aria-checked="q.type === 'multi_select' ? !!modelValue?.includes(o.id) : modelValue === o.id" @click="q.type === 'multi_select' ? flip(o.id) : emit('update:modelValue', modelValue === o.id ? null : o.id)"><span class="mk" :class="{ sq: q.type === 'multi_select' }"><Check v-if="q.type === 'multi_select' ? modelValue?.includes(o.id) : modelValue === o.id" :size="12" :stroke-width="3" /></span>{{ o.name }}</button></div>
    <button v-else-if="q.type === 'checkbox'" type="button" class="o" :class="{ on: modelValue }" :disabled="disabled" role="checkbox" :aria-checked="!!modelValue" @click="emit('update:modelValue', !modelValue)"><span class="mk sq"><Check v-if="modelValue" :size="12" :stroke-width="3" /></span>{{ t('是') }}</button>
    <div v-else-if="q.type === 'date'" class="row"><input :id="'q-' + q.id" :type="timed ? 'datetime-local' : 'date'" class="input" style="max-width: 240px" :disabled="disabled" @change="emit('update:modelValue', val($event) ? { start: timed ? new Date(val($event)).toISOString() : val($event) } : null)"><button type="button" class="btn sm ghost" @click="timed = !timed; emit('update:modelValue', null)">{{ timed ? t('只填日期') : t('加上时间') }}</button></div>
    <input v-else :id="'q-' + q.id" class="input" :disabled="disabled" :type="q.type === 'email' ? 'email' : q.type === 'url' ? 'url' : q.type === 'phone' ? 'tel' : 'text'" :inputmode="q.type === 'number' ? 'decimal' : undefined" :value="modelValue" @input="emit('update:modelValue', q.type === 'number' ? parseNumber(val($event)) : val($event))">
    <p v-if="error" class="err">{{ error }}</p>
  </div>
</template>

<style scoped>
.ff { display: grid; gap: 7px; }
label { font-weight: 600; font-size: 15px; } label i { color: var(--danger); font-style: normal; margin-left: 4px; }
.hint { margin-top: -4px; white-space: pre-wrap; }
.input { height: 38px; } textarea.input { height: auto; }
.opts { display: grid; gap: 6px; }
.o { display: flex; align-items: center; gap: 10px; min-height: 38px; padding: 6px 12px; border-radius: var(--r-2); border: 1px solid var(--line-2); text-align: left; transition: background .12s; } .o:hover:not(:disabled) { background: var(--bg-hover); } .o.on { border-color: var(--accent); background: var(--accent-soft); }
.mk { width: 17px; height: 17px; border-radius: 50%; border: 1.5px solid var(--fg-3); display: grid; place-items: center; color: #fff; flex: none; } .mk.sq { border-radius: 4px; } .on .mk { background: var(--accent); border-color: var(--accent); }
.err { color: var(--danger); font-size: 13px; } .bad .input { border-color: var(--danger); }
</style>
