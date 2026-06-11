<template>
  <el-config-provider :locale="elementLocale">
    <router-view />
  </el-config-provider>
</template>

<script setup>
import { elementLocale } from '@/i18n/index.js'
</script>

<style>
*, *::before, *::after { box-sizing: border-box; }
html, body { margin: 0; padding: 0; height: 100%; font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif; }
#app { height: 100%; }

/* ── 暗色模式自定义 ────────────────────────────── */
html.dark {
  --bg-primary: #141414;
  --bg-secondary: #1d1d1d;
  --bg-hover: #262626;
  --bg-active: #1a3a5c;
  --border-color: #363636;
  --text-primary: #e5e5e5;
  --text-secondary: #a3a3a3;
  --text-muted: #6b6b6b;
}

/* 侧栏 */
html.dark .sidebar {
  background: var(--bg-secondary);
  border-right-color: var(--border-color);
}
html.dark .sidebar-header {
  color: var(--text-primary);
  border-bottom-color: var(--border-color);
}
html.dark .sidebar-section-title { color: var(--text-muted); }
html.dark .table-item:hover { background: var(--bg-hover); }
html.dark .table-item.active { background: var(--bg-active); color: #60a5fa; }
html.dark .table-name { color: var(--text-primary); }
html.dark .table-more { color: var(--text-secondary); }

/* 表格区域 */
html.dark .table-grid-wrap { background: var(--bg-primary); }
html.dark .grid-header { border-bottom-color: var(--border-color); }
html.dark .table-title { color: var(--text-primary); }
html.dark .grid-table { color: var(--text-primary); }
html.dark .th-row-num,
html.dark .th-col,
html.dark .th-add-col {
  background: var(--bg-secondary);
  border-color: var(--border-color);
  color: var(--text-primary);
}
html.dark .th-col:hover,
html.dark .th-add-col:hover { background: var(--bg-hover); }
html.dark .col-name { color: var(--text-primary); }
html.dark .col-resize-handle:hover { background: #4b5563; }
html.dark .col-menu-btn:hover { color: var(--text-primary); background: var(--bg-hover); }
html.dark .row-count { color: var(--text-secondary); background: var(--bg-hover); }
html.dark .table-desc { color: var(--text-secondary); }

html.dark .td-row-num {
  color: var(--text-muted);
  border-color: var(--border-color);
}
html.dark .td-cell {
  border-color: var(--border-color);
}
html.dark .data-row:hover td { background: var(--bg-hover); }
html.dark .td-empty { border-color: var(--border-color); }
html.dark .add-row-tr td { background: var(--bg-secondary); }
html.dark .add-row-cell:focus-within,
html.dark .add-row-cell:hover { background: #1a2332; }

/* 单元格 */
html.dark .empty-hint { color: var(--text-muted); }
html.dark .cell-text input,
html.dark .cell-number input {
  background: transparent;
  color: var(--text-primary);
}

/* Emoji选择器 */
html.dark .emoji-grid {
  background: var(--bg-secondary);
  border-color: var(--border-color);
}
html.dark .emoji-item:hover { background: var(--bg-hover); }
html.dark .emoji-item.selected { background: var(--bg-active); }

/* 弹窗面板 */
html.dark .select-options,
html.dark .tags-panel,
html.dark .rel-panel,
html.dark .ref-panel {
  color: var(--text-primary);
}
html.dark .select-opt-item:hover,
html.dark .tag-opt-item:hover,
html.dark .ref-item:hover { background: var(--bg-hover); }
html.dark .select-opt-item.active,
html.dark .ref-item.active { background: var(--bg-active); }
html.dark .add-row-num:hover { background: #14331f; }
html.dark .clear-btn { border-top-color: var(--border-color); color: var(--text-muted); }

/* 新建行输入框 */
html.dark .new-row-input {
  background: transparent;
  color: var(--text-primary);
}
html.dark .new-row-input:focus { background: #1a2332; }

/* 空状态 */
html.dark .empty-text { color: var(--text-muted); }

/* 拖拽反馈 - 暗色模式 */
html.dark .table-item.drag-over {
  background: #1e3a5f;
  outline-color: #60a5fa;
}
html.dark .children-drop-zone {
  background: #1e293b;
  outline-color: #3b82f6;
}

/* 导入对话框 - 暗色模式 */
html.dark .import-hint { color: var(--text-muted); }
</style>
