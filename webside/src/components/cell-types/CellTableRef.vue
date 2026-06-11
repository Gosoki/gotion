<template>
  <div class="cell-tableref" @click.stop @mousedown.stop>
    <el-popover
      :visible="popVisible"
      :width="240"
      placement="bottom-start"
      :teleported="false"
      @update:visible="v => { if (!v) popVisible = false }"
    >
      <template #reference>
        <div class="ref-display" @click.stop="openPopover">
          <template v-if="targetTable">
            <span class="ref-link" @click.stop="navigate">
              <el-icon><Link /></el-icon>
              {{ targetTable.icon || '' }} {{ targetTable.name }}
            </span>
          </template>
          <span v-else class="empty-hint" @click.stop="openPopover">{{ t('gotion.cell.clickToLinkTable') }}</span>
        </div>
      </template>

      <div class="ref-panel" @click.stop>
        <div class="ref-title">{{ t('gotion.cell.linkTableTitle') }}</div>
        <div class="ref-list">
          <div
            v-for="tb in allTables"
            :key="tb.id"
            class="ref-item"
            :class="{ active: modelValue == tb.id }"
            @click.stop="choose(tb.id)"
          >
            {{ tb.name }}
          </div>
        </div>
        <div v-if="modelValue" class="clear-btn" @click.stop="choose(null)">
          <el-icon><Close /></el-icon> {{ t('gotion.cell.clearLink') }}
        </div>
      </div>
    </el-popover>
  </div>
</template>

<script setup>
import { ref, computed } from 'vue'
import { Link, Close } from '@element-plus/icons-vue'
import { useI18n } from 'vue-i18n'
import { useTableStore } from '@/stores/tableStore.js'
import { useRouter } from 'vue-router'

const { t } = useI18n()
const props = defineProps({
  modelValue: { default: null },
  column: { type: Object, default: () => ({}) },
})
const emit = defineEmits(['update:modelValue', 'change'])

const store = useTableStore()
const router = useRouter()
const popVisible = ref(false)

const allTables = computed(() => store.allTables)
const targetTable = computed(() => store.allTables.find(t => t.id == props.modelValue) || null)

function openPopover() {
  popVisible.value = true
}

function navigate() {
  if (!props.modelValue) return
  popVisible.value = false
  // 使用 replace 避免触发不必要的路由变化
  router.replace(`/table/${props.modelValue}`)
  store.switchTable(props.modelValue)
}

function choose(id) {
  popVisible.value = false
  emit('update:modelValue', id)
  emit('change', id)
}
</script>

<style scoped>
.cell-tableref { width:100%; height:100%; padding:0 6px; cursor:pointer; }
.ref-display { display:flex; align-items:center; height:100%; }
.ref-link { display:flex; align-items:center; gap:4px; color:#409eff; text-decoration:underline; cursor:pointer; }
.ref-link:hover { color:#337ecc; }
.empty-hint { color:#c0c4cc; font-size:12px; cursor:pointer; }
.ref-panel { }
.ref-title { font-size:12px; color:#909399; margin-bottom:8px; }
.ref-list { display:flex; flex-direction:column; gap:2px; max-height:200px; overflow-y:auto; }
.ref-item { padding:6px 8px; border-radius:4px; cursor:pointer; font-size:13px; }
.ref-item:hover { background:#f5f7fa; }
.ref-item.active { background:#ecf5ff; color:#409eff; }
.clear-btn { display:flex; align-items:center; gap:4px; padding:6px 8px; cursor:pointer; color:#909399; font-size:12px; border-top:1px solid #eee; margin-top:4px; }
.clear-btn:hover { color:#f56c6c; }
</style>
