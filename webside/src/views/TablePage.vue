<template>
  <div class="app-layout">
    <Sidebar ref="sidebarRef" />
    <div class="main-content">
      <TableGrid @create-table="sidebarRef?.openCreate?.()" />
    </div>
  </div>
</template>

<script setup>
import { ref } from 'vue'
import Sidebar from '@/components/Sidebar.vue'
import TableGrid from '@/components/TableGrid.vue'

const sidebarRef = ref(null)
</script>

<style scoped>
.app-layout {
  display: flex;
  height: 100vh;
  overflow: hidden;
  background: #fff;
}
.main-content {
  flex: 1;
  display: flex;
  flex-direction: column;
  overflow: hidden;
}
</style>
