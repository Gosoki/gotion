<template>
  <div class="sidebar">
    <div class="sidebar-header">
      <span class="brand">🗂️ {{ t('gotion.sidebar.brand') }}</span>
      <div class="header-actions">
        <el-dropdown trigger="click" @command="onLocaleChange">
          <el-button size="small" text :title="t('gotion.sidebar.language')">
            <el-icon><Promotion /></el-icon>
          </el-button>
          <template #dropdown>
            <el-dropdown-menu>
              <el-dropdown-item
                v-for="code in SUPPORTED_LOCALES"
                :key="code"
                :command="code"
                :disabled="locale === code"
              >{{ t(`lang.${code}`) }}</el-dropdown-item>
            </el-dropdown-menu>
          </template>
        </el-dropdown>
        <el-button size="small" text @click="toggleDark" :title="isDark ? t('gotion.sidebar.lightMode') : t('gotion.sidebar.darkMode')">
          <el-icon><component :is="isDark ? 'Sunny' : 'Moon'" /></el-icon>
        </el-button>
        <el-button size="small" text @click="toggleAllExpand" :title="allExpanded ? t('gotion.sidebar.collapseAll') : t('gotion.sidebar.expandAll')">
          <el-icon><component :is="allExpanded ? 'FolderOpened' : 'Folder'" /></el-icon>
        </el-button>
      </div>
    </div>

    <div class="sidebar-section-title">{{ t('gotion.sidebar.sectionTables') }}</div>

    <div class="table-list">
      <template v-for="tbl in topTables" :key="tbl.id">
        <!-- 有子表的父表 -->
        <div v-if="tbl.children && tbl.children.length > 0" class="table-group">
          <div
            class="table-item parent-item"
            :class="{ active: tbl.id === currentTableId, expanded: expandedIds.has(tbl.id), 'drag-over': dragOverId === tbl.id }"
            draggable="true"
            @click="toggleExpand(tbl.id)"
            @dragstart="onTableDragStart($event, tbl)"
            @dragover.prevent="onTableDragOver($event, tbl)"
            @dragleave="onTableDragLeave($event, tbl)"
            @drop="onTableDrop($event, tbl)"
            @dragend="onTableDragEnd"
          >
            <el-icon class="expand-icon" :class="{ rotated: expandedIds.has(tbl.id) }">
              <ArrowRight />
            </el-icon>
            <span class="table-icon">{{ tbl.icon }}</span>
            <span class="table-name">{{ tbl.name }}</span>
            <el-dropdown trigger="click" @command="cmd => onTableCmd(cmd, tbl)" @click.stop>
              <span class="table-more" @click.stop><el-icon><MoreFilled /></el-icon></span>
              <template #dropdown>
                <el-dropdown-menu>
                  <el-dropdown-item command="rename">{{ t('gotion.sidebar.rename') }}</el-dropdown-item>
                  <el-dropdown-item command="add-child">{{ t('gotion.sidebar.addChild') }}</el-dropdown-item>
                  <el-dropdown-item command="delete" divided style="color:#f56c6c">{{ t('common.delete') }}</el-dropdown-item>
                </el-dropdown-menu>
              </template>
            </el-dropdown>
          </div>
          <!-- 子表列表 -->
          <div
            v-show="expandedIds.has(tbl.id)"
            class="children-list"
            :class="{ 'children-drop-zone': dragOverId === 'children-' + tbl.id }"
            @dragover.prevent="onChildrenDragOver($event, tbl)"
            @dragleave="onChildrenDragLeave($event, tbl)"
            @drop="onChildrenDrop($event, tbl)"
          >
            <div
              v-for="child in tbl.children"
              :key="child.id"
              class="table-item child-item"
              :class="{ active: child.id === currentTableId, 'drag-over': dragOverId === child.id }"
              draggable="true"
              @click="selectTable(child.id)"
              @dragstart="onTableDragStart($event, child)"
              @dragover.prevent="onTableDragOver($event, child)"
              @dragleave="onTableDragLeave($event, child)"
              @drop="onTableDrop($event, child)"
              @dragend="onTableDragEnd"
            >
              <span class="table-icon">{{ child.icon }}</span>
              <span class="table-name">{{ child.name }}</span>
              <el-dropdown trigger="click" @command="cmd => onTableCmd(cmd, child)" @click.stop>
                <span class="table-more" @click.stop><el-icon><MoreFilled /></el-icon></span>
                <template #dropdown>
                  <el-dropdown-menu>
                    <el-dropdown-item command="rename">{{ t('gotion.sidebar.rename') }}</el-dropdown-item>
                    <el-dropdown-item command="delete" divided style="color:#f56c6c">{{ t('common.delete') }}</el-dropdown-item>
                  </el-dropdown-menu>
                </template>
              </el-dropdown>
            </div>
          </div>
        </div>

        <!-- 无子表的顶级表 -->
        <div v-else
          class="table-item"
          :class="{ active: tbl.id === currentTableId, 'drag-over': dragOverId === tbl.id }"
          draggable="true"
          @click="selectTable(tbl.id)"
          @dragstart="onTableDragStart($event, tbl)"
          @dragover.prevent="onTableDragOver($event, tbl)"
          @dragleave="onTableDragLeave($event, tbl)"
          @drop="onTableDrop($event, tbl)"
          @dragend="onTableDragEnd"
        >
          <span class="table-icon">{{ tbl.icon }}</span>
          <span class="table-name">{{ tbl.name }}</span>
          <el-dropdown trigger="click" @command="cmd => onTableCmd(cmd, tbl)" @click.stop>
            <span class="table-more" @click.stop><el-icon><MoreFilled /></el-icon></span>
            <template #dropdown>
              <el-dropdown-menu>
                <el-dropdown-item command="rename">{{ t('gotion.sidebar.rename') }}</el-dropdown-item>
                <el-dropdown-item command="add-child">{{ t('gotion.sidebar.addChild') }}</el-dropdown-item>
                <el-dropdown-item command="delete" divided style="color:#f56c6c">{{ t('common.delete') }}</el-dropdown-item>
              </el-dropdown-menu>
            </template>
          </el-dropdown>
        </div>
      </template>
    </div>

    <div class="sidebar-actions">
      <el-button size="small" @click="showCreate = true; createParentId = null" :icon="Plus" type="primary" plain style="width:100%">
        {{ t('gotion.sidebar.newTopTable') }}
      </el-button>
    </div>

    <!-- 新建表弹窗 -->
    <el-dialog v-model="showCreate" :title="createParentId ? t('gotion.sidebar.createChildTable') : t('gotion.sidebar.createTopTable')" width="380px">
      <el-form @submit.prevent>
        <el-form-item :label="t('gotion.sidebar.iconLabel')">
          <EmojiPicker v-model="newIcon" />
        </el-form-item>
        <el-form-item :label="t('gotion.sidebar.nameLabel')">
          <el-input v-model="newName" :placeholder="t('gotion.sidebar.tableNamePlaceholder')" @keydown.enter="doCreate" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showCreate = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" @click="doCreate">{{ t('common.create') }}</el-button>
      </template>
    </el-dialog>

    <!-- 重命名弹窗 -->
    <el-dialog v-model="showRename" :title="t('gotion.sidebar.renameTable')" width="380px">
      <el-form @submit.prevent>
        <el-form-item :label="t('gotion.sidebar.iconLabel')">
          <EmojiPicker v-model="renameIcon" />
        </el-form-item>
        <el-form-item :label="t('gotion.sidebar.nameLabel')">
          <el-input v-model="renameName" @keydown.enter="doRename" />
        </el-form-item>
      </el-form>
      <template #footer>
        <el-button @click="showRename = false">{{ t('common.cancel') }}</el-button>
        <el-button type="primary" @click="doRename">{{ t('common.save') }}</el-button>
      </template>
    </el-dialog>
  </div>
</template>

<script setup>
import { ref, computed, reactive, watch } from 'vue'
import { MoreFilled, Plus, ArrowRight, Sunny, Moon, Promotion } from '@element-plus/icons-vue'
import { ElMessageBox, ElMessage } from 'element-plus'
import { useI18n } from 'vue-i18n'
import { useTableStore } from '@/stores/tableStore.js'
import { useRouter } from 'vue-router'
import { setLocale, SUPPORTED_LOCALES } from '@/i18n/index.js'
import EmojiPicker from './EmojiPicker.vue'
import { useDarkMode } from '@/composables/useDarkMode.js'

const store = useTableStore()
const router = useRouter()
const { t, locale } = useI18n()
const topTables = computed(() => store.topTables)
const currentTableId = computed(() => store.currentTableId)

const { isDark, toggleDark } = useDarkMode()

function onLocaleChange(code) {
  setLocale(code)
}

// 展开的父表ID集合
const expandedIds = reactive(new Set())

// 是否全部展开
const allExpanded = computed(() => {
  const parentIds = topTables.value.filter(tbl => tbl.children?.length > 0).map(tbl => tbl.id)
  return parentIds.length > 0 && parentIds.every(id => expandedIds.has(id))
})

// 监听表列表变化，自动展开新增的父表
watch(topTables, (newVal) => {
  for (const tbl of newVal) {
    if (tbl.children && tbl.children.length > 0) {
      expandedIds.add(tbl.id)
    }
  }
}, { immediate: true, deep: true })

// 切换单个展开
function toggleExpand(id) {
  if (expandedIds.has(id)) {
    expandedIds.delete(id)
  } else {
    expandedIds.add(id)
  }
  // 同时切换显示该表的数据
  selectTable(id)
}

// 切换全部展开/折叠
function toggleAllExpand() {
  if (allExpanded.value) {
    expandedIds.clear()
  } else {
    for (const tbl of topTables.value) {
      if (tbl.children && tbl.children.length > 0) {
        expandedIds.add(tbl.id)
      }
    }
  }
}

// 选择表（不改变展开状态）
function selectTable(id) {
  store.switchTable(id)
  router.push(`/table/${id}`)
}

const showCreate = ref(false)
const newName = ref('')
const newIcon = ref('')
const createParentId = ref(null)

// 供 TablePage 空状态按钮调用
function openCreate() {
  createParentId.value = null
  newName.value = ''
  newIcon.value = ''
  showCreate.value = true
}
defineExpose({ openCreate })

const showRename = ref(false)
const renameName = ref('')
const renameIcon = ref('')
const renameTarget = ref(null)

async function doCreate() {
  if (!newName.value.trim()) return
  const created = await store.addTable(newName.value.trim(), newIcon.value || '', createParentId.value)
  if (created) {
    const newId = created.id
    selectTable(newId)
    // 如果是子表，展开父表
    if (createParentId.value) {
      expandedIds.add(createParentId.value)
    }
  }
  newName.value = ''
  newIcon.value = ''
  createParentId.value = null
  showCreate.value = false
}

function onTableCmd(cmd, tbl) {
  if (cmd === 'rename') {
    renameTarget.value = tbl
    renameName.value = tbl.name
    renameIcon.value = tbl.icon || ''
    showRename.value = true
  } else if (cmd === 'add-child') {
    createParentId.value = tbl.id
    newName.value = ''
    newIcon.value = ''
    showCreate.value = true
  } else if (cmd === 'delete') {
    const childCount = tbl.children?.length || 0
    const msg = childCount > 0
      ? t('gotion.sidebar.deleteConfirmWithChildren', { name: tbl.name, count: childCount })
      : t('gotion.sidebar.deleteConfirmSingle', { name: tbl.name })
    ElMessageBox.confirm(msg, t('gotion.sidebar.deleteConfirmTitle'), { type: 'warning', confirmButtonText: t('common.delete'), confirmButtonClass: 'el-button--danger' })
      .then(() => store.removeTable(tbl.id))
      .catch(() => {})
  }
}

async function doRename() {
  if (!renameTarget.value || !renameName.value.trim()) return
  await store.updateTableMeta(renameTarget.value.id, {
    name: renameName.value.trim(),
    icon: renameIcon.value || '',
  })
  showRename.value = false
}

// ── 表格拖拽移动层级 ─────────────────────────────────────
const dragTable = ref(null)
const dragOverId = ref(null)

function onTableDragStart(e, table) {
  dragTable.value = table
  e.dataTransfer.effectAllowed = 'move'
  e.dataTransfer.setData('text/plain', String(table.id))
}

function onTableDragOver(e, target) {
  if (!dragTable.value || dragTable.value.id === target.id) return
  // 不能拖到自己的子表上
  if (dragTable.value.children?.some(c => c.id === target.id)) return
  dragOverId.value = target.id
  e.dataTransfer.dropEffect = 'move'
}

function onTableDragLeave(e, target) {
  if (dragOverId.value === target.id) {
    dragOverId.value = null
  }
}

// 侧栏只渲染两级，带子表的表不能再被嵌套到别的表下，否则其子表会从界面上消失
function canNest(table) {
  if (table.children?.length > 0) {
    ElMessage.warning(t('gotion.sidebar.hasChildrenCannotMove', { name: table.name }))
    return false
  }
  return true
}

async function onTableDrop(e, target) {
  e.preventDefault()
  if (!dragTable.value || dragTable.value.id === target.id) return

  // 判断目标类型
  // 如果目标是子表，移动到该子表的父表下（同级）
  // 如果目标是父表，询问是否要成为子表

  const sourceId = dragTable.value.id
  dragOverId.value = null

  // 如果目标是子表，让源表成为同一父表下的子表（同级排列）
  if (target.parent_id) {
    if (!canNest(dragTable.value)) return
    await store.moveTable(sourceId, target.parent_id)
    // 展开父表
    expandedIds.add(target.parent_id)
    return
  }

  // 目标是父表或顶级表：询问是否成为子表
  if (!canNest(dragTable.value)) return
  try {
    await ElMessageBox.confirm(
      t('gotion.sidebar.moveIntoConfirm', { source: dragTable.value.name, target: target.name }),
      t('gotion.sidebar.moveTableTitle'),
      { confirmButtonText: t('gotion.sidebar.moveIntoBtn'), cancelButtonText: t('common.cancel') }
    )
    await store.moveTable(sourceId, target.id)
    expandedIds.add(target.id)
  } catch {
    // 取消操作
  }
}

function onChildrenDragOver(e, parentTable) {
  if (!dragTable.value) return
  if (dragTable.value.id === parentTable.id) return
  if (dragTable.value.children?.some(c => c.id === parentTable.id)) return
  dragOverId.value = 'children-' + parentTable.id
  e.dataTransfer.dropEffect = 'move'
}

function onChildrenDragLeave(e, parentTable) {
  if (dragOverId.value === 'children-' + parentTable.id) {
    dragOverId.value = null
  }
}

async function onChildrenDrop(e, parentTable) {
  e.preventDefault()
  if (!dragTable.value || dragTable.value.id === parentTable.id) return
  dragOverId.value = null
  if (!canNest(dragTable.value)) return
  await store.moveTable(dragTable.value.id, parentTable.id)
  expandedIds.add(parentTable.id)
}

function onTableDragEnd() {
  dragTable.value = null
  dragOverId.value = null
}
</script>

<style scoped>
.sidebar {
  width: 240px;
  min-width: 240px;
  height: 100%;
  background: #f9fafb;
  border-right: 1px solid #e5e7eb;
  display: flex;
  flex-direction: column;
  padding: 0;
}
.sidebar-header {
  padding: 16px 12px 8px;
  font-size: 16px;
  font-weight: 600;
  color: #1a1a2e;
  border-bottom: 1px solid #e5e7eb;
  display: flex;
  align-items: center;
  justify-content: space-between;
}
.brand { display:flex; align-items:center; gap:6px; }
.header-actions { display:flex; align-items:center; gap:2px; }
.sidebar-section-title {
  padding: 10px 16px 4px;
  font-size: 11px;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  color: #9ca3af;
}
.table-list { flex: 1; overflow-y: auto; padding: 4px 8px; }

.table-group { margin-bottom: 2px; }

.table-item {
  display: flex;
  align-items: center;
  gap: 6px;
  padding: 7px 8px;
  border-radius: 6px;
  cursor: pointer;
  user-select: none;
  position: relative;
}
.table-item:hover { background: #e9ecef; }
.table-item.active { background: #dbeafe; color: #1d4ed8; }

.parent-item {
  font-weight: 500;
}
.parent-item .expand-icon {
  font-size: 12px;
  color: #6b7280;
  transition: transform 0.15s;
}
.parent-item .expand-icon.rotated {
  transform: rotate(90deg);
}

.child-item {
  padding-left: 28px;
  font-size: 13px;
}

.table-icon { font-size: 16px; line-height: 1; }
.table-name { flex: 1; font-size: 13px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap; }
.table-more {
  opacity: 0;
  transition: opacity 0.15s;
  padding: 2px;
  border-radius: 4px;
  cursor: pointer;
  color: #6b7280;
}
.table-item:hover .table-more { opacity: 1; }

.children-list {
  padding-left: 0;
  min-height: 4px;
}

/* 拖拽反馈 */
.table-item.drag-over {
  background: #dbeafe;
  outline: 2px dashed #3b82f6;
  outline-offset: -2px;
}
.children-drop-zone {
  background: #eff6ff;
  outline: 2px dashed #60a5fa;
  border-radius: 4px;
}

.sidebar-actions { padding: 8px 12px 16px; }
</style>
