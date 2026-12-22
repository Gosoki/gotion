<script setup lang="ts">
/** 非文本类型的值编辑面板（选项 / 日期 / 人员 / 关联 / 地点 / 文件），不含弹层外壳。 */
import type { Prop } from '@/types'
import DatePicker from '@/ui/DatePicker.vue'
import FilesEditor from './FilesEditor.vue'
import OptionEditor from './OptionEditor.vue'
import PersonPicker from './PersonPicker.vue'
import PlaceEditor from './PlaceEditor.vue'
import RelationPicker from './RelationPicker.vue'

defineProps<{ prop: Prop; value: any; rowId: string; initial?: string }>()
const emit = defineEmits<{ change: [v: any]; done: [] }>()
</script>

<template>
  <OptionEditor v-if="prop.type === 'select' || prop.type === 'status'" :prop="prop" :row-id="rowId" :model-value="value ? [value] : []" :initial="initial" @update:model-value="emit('change', $event[0] ?? null)" @done="emit('done')" />
  <OptionEditor v-else-if="prop.type === 'multi_select'" :prop="prop" :row-id="rowId" multi :model-value="value ?? []" :initial="initial" @update:model-value="emit('change', $event)" @done="emit('done')" />
  <DatePicker v-else-if="prop.type === 'date'" :model-value="value" :initial="initial" @update:model-value="emit('change', $event)" @done="emit('done')" />
  <PersonPicker v-else-if="prop.type === 'person'" :model-value="value ?? []" :single="prop.config.limit === 1" :initial="initial" @update:model-value="emit('change', $event)" @done="emit('done')" />
  <RelationPicker v-else-if="prop.type === 'relation' || prop.type === 'page_ref'" :prop="prop" :model-value="value ?? []" :self="rowId" :initial="initial" @update:model-value="emit('change', $event)" @done="emit('done')" />
  <PlaceEditor v-else-if="prop.type === 'place'" :model-value="value" :initial="initial" @update:model-value="emit('change', $event)" @done="emit('done')" />
  <FilesEditor v-else-if="prop.type === 'files'" :model-value="value ?? []" :page-id="rowId" @update:model-value="emit('change', $event)" />
</template>
