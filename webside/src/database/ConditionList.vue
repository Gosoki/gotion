<script setup lang="ts">
/** 自动化用的条件：全部满足才算数。由服务端判断，所以只提供它认得的几种比较。 */
import { Plus, X } from '@lucide/vue'
import { computed } from 'vue'
import { t } from '@/lib/i18n'
import { liveProps } from '@/store/records'
import { openMenu } from '@/store/ui'
import { ensureDb } from './engine'
import { PROP_ICONS } from './icons'
import PropInput from './PropInput.vue'
import { isEditable } from './values'

interface Cond { prop: string; op: string; value?: any }
const p = defineProps<{ modelValue: Cond[]; databaseId: string; linkable?: boolean; addLabel: string }>()
const emit = defineEmits<{ 'update:modelValue': [v: Cond[]] }>()
const d = computed(() => ensureDb(p.databaseId)), get = (id: string) => d.value?.props.get(id), props = computed(() => (d.value ? liveProps(d.value) : []).filter((x) => isEditable(x) && x.type !== 'files' && x.type !== 'place'))
const LINK = ['relation', 'page_ref'], OP: Record<string, string> = { is: t('是'), not: t('不是'), empty: t('为空'), filled: t('不为空'), this: t('链接着触发的条目') }
const opsOf = (id: string) => { const x = get(id); return x?.type === 'checkbox' ? ['is'] : LINK.includes(x?.type ?? '') ? [...(p.linkable ? ['this'] : []), 'is', 'not', 'empty', 'filled'] : ['is', 'not', 'empty', 'filled'] }
const upd = (i: number, x: Partial<Cond>) => emit('update:modelValue', p.modelValue.map((c, j) => (j === i ? { ...c, ...x } : c)))
const add = (e: MouseEvent) => openMenu(e, props.value.map((x) => ({ icon: PROP_ICONS[x.type], label: x.name, run: () => emit('update:modelValue', [...p.modelValue, { prop: x.id, op: opsOf(x.id)[0]!, ...(x.type === 'checkbox' ? { value: true } : {}) }]) })), { search: true })
</script>

<template>
  <div v-for="(c, i) in modelValue" :key="i" class="cd">
    <span class="ellipsis" :class="{ gone: !get(c.prop) || get(c.prop)!.deleted_at }">{{ get(c.prop)?.name ?? t('已删除的属性') }}</span>
    <select class="input sm" :value="c.op" :aria-label="t('条件')" @change="upd(i, { op: ($event.target as HTMLSelectElement).value })"><option v-for="o in opsOf(c.prop)" :key="o" :value="o">{{ OP[o] }}</option></select>
    <PropInput v-if="['is', 'not'].includes(c.op) && get(c.prop)" :prop="get(c.prop)!" :model-value="c.value" @update:model-value="upd(i, { value: $event })" /><span v-else />
    <button class="icon-btn sm" :aria-label="t('移除')" @click="emit('update:modelValue', modelValue.filter((_, j) => j !== i))"><X :size="13" /></button>
  </div>
  <button class="btn sm ghost" style="justify-self: start; align-self: start" @click="add"><Plus :size="13" />{{ addLabel }}</button>
</template>

<style scoped>
.cd { display: grid; grid-template-columns: minmax(60px, .8fr) minmax(84px, .8fr) minmax(0, 1.2fr) 22px; align-items: center; gap: 6px; width: 100%; font-size: 13px; } .gone { color: var(--danger); }
</style>
