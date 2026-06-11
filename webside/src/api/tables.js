import http from './http.js'

// ── Tables ──────────────────────────────────────────────
export const getTables = () => http.get('/tables')
export const createTable = (data) => http.post('/tables', data)
export const getTable = (id) => http.get(`/tables/${id}`)
export const updateTable = (id, data) => http.put(`/tables/${id}`, data)
export const deleteTable = (id) => http.delete(`/tables/${id}`)
export const reorderTables = (items) => http.patch('/tables/reorder', { items })

// ── Columns ─────────────────────────────────────────────
export const getColumns = (tableId) => http.get(`/tables/${tableId}/columns`)
export const createColumn = (tableId, data) => http.post(`/tables/${tableId}/columns`, data)
export const updateColumn = (tableId, colId, data) => http.put(`/tables/${tableId}/columns/${colId}`, data)
export const deleteColumn = (tableId, colId) => http.delete(`/tables/${tableId}/columns/${colId}`)
export const reorderColumns = (tableId, items) => http.patch(`/tables/${tableId}/columns/reorder`, { items })

// ── Rows ────────────────────────────────────────────────
export const getRows = (tableId, params) => http.get(`/tables/${tableId}/rows`, { params })
export const createRow = (tableId, data) => http.post(`/tables/${tableId}/rows`, data)
export const updateRow = (tableId, rowId, data) => http.put(`/tables/${tableId}/rows/${rowId}`, data)
export const deleteRow = (tableId, rowId) => http.delete(`/tables/${tableId}/rows/${rowId}`)

// ── Import ───────────────────────────────────────────────
export const importFromFile = (tableId, file, hasHeader = true) => {
  const formData = new FormData()
  formData.append('file', file)
  formData.append('has_header', hasHeader)
  return http.post(`/tables/${tableId}/import`, formData, {
    headers: { 'Content-Type': 'multipart/form-data' }
  })
}

// ── Demo ────────────────────────────────────────────────
export const initDemo = () => http.get('/init-demo')
