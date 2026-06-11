<template>
  <div class="cell-tags" @click.stop @mousedown.stop>
    <el-popover
      :visible="popVisible"
      :width="240"
      placement="bottom-start"
      :teleported="false"
      @update:visible="v => { if (!v) popVisible = false }"
    >
      <template #reference>
        <div class="tags-display" @click="popVisible = !popVisible">
          <el-tag
            v-for="tag in currentTags"
            :key="tag"
            :color="tagColor(tag)"
            effect="dark"
            size="small"
            round
            closable
            @close.stop="removeTag(tag)"
            class="tag-chip"
          >{{ tag }}</el-tag>
          <span v-if="!currentTags.length" class="empty-hint">{{ t('gotion.cell.clickToAddTags') }}</span>
        </div>
      </template>

      <div class="tags-panel">
        <div class="tags-title">{{ t('gotion.cell.selectTags') }}</div>
        <div class="tags-opts">
          <div
            v-for="opt in options"
            :key="opt.label"
            class="tag-opt-item"
            @click="toggleTag(opt.label)"
          >
            <el-tag :color="opt.color" effect="dark" size="small" round>{{ opt.label }}</el-tag>
            <el-icon v-if="currentTags.includes(opt.label)" class="check-icon"><Check /></el-icon>
          </div>
        </div>
        <div v-if="!options.length" class="no-opts">{{ t('gotion.cell.noTagOptions') }}</div>
      </div>
    </el-popover>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { Check } from '@element-plus/icons-vue'
import { useI18n } from 'vue-i18n'

const { t } = useI18n()
const props = defineProps({
  modelValue: { default: () => [] },
  column: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'change'])

const popVisible = ref(false)
const options = computed(() => props.column?.config?.options || [])
const currentTags = computed(() => {
  if (!props.modelValue) return []
  return Array.isArray(props.modelValue) ? props.modelValue : [props.modelValue]
})

function tagColor(label) {
  return options.value.find(o => o.label === label)?.color || '#909399'
}

function toggleTag(label) {
  const tags = [...currentTags.value]
  const idx = tags.indexOf(label)
  if (idx === -1) tags.push(label)
  else tags.splice(idx, 1)
  emit('update:modelValue', tags)
  emit('change', tags)
}

function removeTag(label) {
  const tags = currentTags.value.filter(t => t !== label)
  emit('update:modelValue', tags)
  emit('change', tags)
}
</script>

<style scoped>
.cell-tags { width:100%; height:100%; padding:0 4px; cursor:pointer; }
.tags-display { display:flex; flex-wrap:wrap; align-items:center; gap:3px; min-height:28px; padding:2px 0; }
.tag-chip { cursor:default; }
.empty-hint { color:#c0c4cc; font-size:12px; }
.tags-panel { }
.tags-title { font-size:12px; color:#909399; margin-bottom:8px; }
.tags-opts { display:flex; flex-direction:column; gap:4px; }
.tag-opt-item { display:flex; align-items:center; justify-content:space-between; padding:4px 6px; border-radius:4px; cursor:pointer; }
.tag-opt-item:hover { background:#f5f7fa; }
.check-icon { color:#67c23a; font-size:14px; }
.no-opts { color:#c0c4cc; font-size:12px; text-align:center; padding:8px 0; }
</style>
