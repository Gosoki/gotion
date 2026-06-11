import { defineStore } from 'pinia'
import { ref, computed } from 'vue'
import * as api from '@/api/tables.js'
import { ElMessage } from 'element-plus'

export const useTableStore = defineStore('table', () => {
  // 顶级表列表（含 children 数组）
  const topTables = ref([])
  // 当前打开的表 ID
  const currentTableId = ref(null)
  // 当前表的列
  const columns = ref([])
  // 当前表的行
  const rows = ref([])
  // 加载状态
  const loading = ref(false)

  // 扁平化所有表（顶级 + 子表）用于快速查找
  const allTables = computed(() => {
    const result = []
    for (const t of topTables.value) {
      result.push({ ...t, children: undefined })
      if (t.children) {
        for (const c of t.children) {
          result.push(c)
        }
      }
    }
    return result
  })

  const currentTable = computed(() => allTables.value.find(t => t.id === currentTableId.value) || null)

  // ── 加载所有表 ──────────────────────────────────────────
  async function fetchTables() {
    try {
      topTables.value = await api.getTables()
    } catch (e) {
      ElMessage.error(e.message)
    }
  }

  // ── 切换当前表 ──────────────────────────────────────────
  async function switchTable(tableId) {
    if (currentTableId.value === tableId) return
    currentTableId.value = tableId
    columns.value = []
    rows.value = []
    await loadTableData(tableId)
  }

  async function loadTableData(tableId) {
    loading.value = true
    try {
      const [cols, rws] = await Promise.all([
        api.getColumns(tableId),
        api.getRows(tableId),
      ])
      // 快速切表时旧请求可能后到，丢弃已过期的响应
      if (currentTableId.value !== tableId) return
      columns.value = cols
      rows.value = rws
    } catch (e) {
      ElMessage.error(e.message)
    } finally {
      loading.value = false
    }
  }

  // ── 新建表 ──────────────────────────────────────────────
  async function addTable(name, icon = '', parentId = null) {
    try {
      const t = await api.createTable({ name, icon, parent_id: parentId })
      // 刷新列表
      await fetchTables()
      return t
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 更新表 ──────────────────────────────────────────────
  async function updateTableMeta(id, data) {
    try {
      const updated = await api.updateTable(id, data)
      await fetchTables()
      return updated
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 移动表（改变父级） ──────────────────────────────────
  async function moveTable(id, newParentId) {
    try {
      await api.updateTable(id, { parent_id: newParentId })
      await fetchTables()
      return true
    } catch (e) {
      ElMessage.error(e.message)
      return false
    }
  }

  // ── 删除表 ──────────────────────────────────────────────
  async function removeTable(id) {
    try {
      await api.deleteTable(id)
      await fetchTables()
      if (currentTableId.value === id) {
        currentTableId.value = allTables.value[0]?.id || null
        if (currentTableId.value) await loadTableData(currentTableId.value)
        else { columns.value = []; rows.value = [] }
      }
    } catch (e) {
      ElMessage.error(e.message)
    }
  }

  // ── 新建列 ──────────────────────────────────────────────
  async function addColumn(tableId, colData) {
    try {
      const col = await api.createColumn(tableId, colData)
      columns.value.push(col)
      return col
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 更新列 ──────────────────────────────────────────────
  async function updateCol(tableId, colId, data) {
    try {
      const updated = await api.updateColumn(tableId, colId, data)
      const idx = columns.value.findIndex(c => c.id === colId)
      if (idx !== -1) columns.value[idx] = updated

      return updated
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 删除列 ──────────────────────────────────────────────
  async function removeColumn(tableId, colId) {
    try {
      await api.deleteColumn(tableId, colId)
      columns.value = columns.value.filter(c => c.id !== colId)
    } catch (e) {
      ElMessage.error(e.message)
    }
  }

  // ── 新建行 ──────────────────────────────────────────────
  async function addRow(tableId, data = {}) {
    try {
      const row = await api.createRow(tableId, { data })
      rows.value.push(row)
      return row
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 更新行 ──────────────────────────────────────────────
  async function updateRow(tableId, rowId, data) {
    try {
      const updated = await api.updateRow(tableId, rowId, { data })
      const idx = rows.value.findIndex(r => r.id === rowId)
      if (idx !== -1) rows.value[idx] = updated
      return updated
    } catch (e) {
      ElMessage.error(e.message)
      return null
    }
  }

  // ── 删除行 ──────────────────────────────────────────────
  async function removeRow(tableId, rowId) {
    try {
      await api.deleteRow(tableId, rowId)
      rows.value = rows.value.filter(r => r.id !== rowId)
    } catch (e) {
      ElMessage.error(e.message)
    }
  }

  return {
    topTables, currentTableId, columns, rows, loading,
    allTables, currentTable,
    fetchTables, switchTable, loadTableData,
    addTable, updateTableMeta, removeTable, moveTable,
    addColumn, updateCol, removeColumn,
    addRow, updateRow, removeRow,
  }
})
