<script setup lang="ts">
import { onMounted, ref } from 'vue'
import { get } from '@/lib/api'
import { ago } from '@/lib/dates'
import { t } from '@/lib/i18n'
import { member } from '@/store/records'
import { toastError } from '@/store/ui'
import Avatar from '@/ui/Avatar.vue'
import Dialog from '@/ui/Dialog.vue'

const p = defineProps<{ id: string }>()
const emit = defineEmits<{ close: [] }>()
const list = ref<{ user_id: string; visited_at: number; count: number }[] | null>(null)
onMounted(async () => { try { list.value = await get(`/pages/${p.id}/viewers`) } catch (e) { toastError(e); emit('close') } })
</script>

<template>
  <Dialog :title="t('谁看过')" @close="emit('close')">
    <div class="b scroll">
      <p class="hint">{{ t('最近打开过这一页的人。不想被看到的话，可以在「偏好」里关掉。') }}</p>
      <div v-if="!list" class="skeleton" style="height: 40px" />
      <div v-for="x in list" :key="x.user_id" class="r"><Avatar :user="member(x.user_id) ?? { id: x.user_id, name: '?' }" :size="28" /><b class="grow ellipsis">{{ member(x.user_id)?.name ?? t('已离开的成员') }}</b><span class="dimmer">{{ t('{n} 次', { n: x.count }) }}</span><span class="dim">{{ ago(x.visited_at) }}</span></div>
    </div>
  </Dialog>
</template>

<style scoped>.b { padding: 0 22px 20px; max-height: 60vh; display: grid; gap: 2px; } .hint { padding-bottom: 8px; } .r { display: flex; align-items: center; gap: 12px; min-height: 44px; font-size: 14px; } .r b { font-weight: 500; } .r .dim { min-width: 76px; text-align: right; }</style>
