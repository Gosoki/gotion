<script setup lang="ts">
/** 全局浮层：命令式菜单、确认框、提示条。 */
import { AlertCircle, CheckCircle2, X } from '@lucide/vue'
import { ref, watch } from 'vue'
import { t } from '@/lib/i18n'
import { asking, closeMenu, dismiss, menu, toasts } from '@/store/ui'
import Dialog from './Dialog.vue'
import Menu from './Menu.vue'

const value = ref('')
watch(asking, (a) => { value.value = a?.input?.value ?? '' })
function answer(ok: boolean) { const a = asking.value; asking.value = null; a?.resolve(ok ? (a.input ? value.value : true) : null) }
</script>

<template>
  <Menu v-if="menu" :key="menu.id" :anchor="menu.anchor" :items="menu.items" :placement="menu.placement" :search="menu.search" :width="menu.width" @close="closeMenu" @close-all="closeMenu" />
  <Dialog v-if="asking" :width="400" bare :title="asking.title" @close="answer(false)">
    <form class="ask" @submit.prevent="answer(true)">
      <h2>{{ asking.title }}</h2>
      <p v-if="asking.text">{{ asking.text }}</p>
      <input v-if="asking.input" v-model="value" class="input" :type="asking.input.type ?? 'text'" :placeholder="asking.input.placeholder" autofocus>
      <div class="acts"><button type="button" class="btn" @click="answer(false)">{{ t('取消') }}</button><button class="btn primary" :class="{ danger: asking.danger }" :autofocus="!asking.input">{{ asking.ok ?? t('确定') }}</button></div>
    </form>
  </Dialog>
  <Teleport to="body">
    <TransitionGroup tag="div" name="toast" class="toasts" aria-live="polite">
      <div v-for="x in toasts" :key="x.id" class="toast" :class="x.kind">
        <AlertCircle v-if="x.kind === 'error'" :size="16" /><CheckCircle2 v-else-if="x.kind === 'success'" :size="16" />
        <span class="grow">{{ x.text }}</span>
        <button v-if="x.action" class="act" @click="x.action.run(); dismiss(x)">{{ x.action.label }}</button>
        <button v-if="x.progress === undefined" class="x" :aria-label="t('关闭')" @click="dismiss(x)"><X :size="14" /></button>
        <i v-else :style="{ width: x.progress * 100 + '%' }" />
      </div>
    </TransitionGroup>
  </Teleport>
</template>

<style scoped>
.ask { padding: 22px; display: flex; flex-direction: column; gap: 12px; }
.ask h2 { font-size: 16px; }
.ask p { color: var(--fg-2); white-space: pre-line; }
.acts { display: flex; justify-content: flex-end; gap: 8px; padding-top: 6px; }
.toasts { position: fixed; z-index: 100; bottom: 22px; left: 50%; transform: translateX(-50%); display: flex; flex-direction: column; align-items: center; gap: 8px; pointer-events: none; transition: bottom .18s; }
/* 让开底部的批量操作栏 */
:global(body:has(> .bb) .toasts) { bottom: 78px; }
.toast { pointer-events: auto; display: flex; align-items: center; gap: 10px; min-height: 38px; padding: 7px 8px 7px 14px; border-radius: var(--r-3); background: #24231f; color: #f4f2ea; box-shadow: var(--shadow-3); max-width: min(520px, calc(100vw - 24px)); position: relative; overflow: hidden; }
[data-theme=dark] .toast { background: #3a3933; }
.error svg:first-child { color: #ff9d8d; }
.success svg:first-child { color: #8fd8ac; }
.act { color: #a5dccd; font-weight: 600; padding: 3px 8px; border-radius: var(--r-1); white-space: nowrap; }
.act:hover { background: rgba(255, 255, 255, .1); }
.x { opacity: .55; padding: 4px; display: grid; }
.x:hover { opacity: 1; }
.toast i { position: absolute; left: 0; bottom: 0; height: 2px; background: #7cc7b5; transition: width .2s; }
.toast-enter-from, .toast-leave-to { opacity: 0; transform: translateY(10px); }
.toast-enter-active, .toast-leave-active { transition: all .2s var(--ease); }
.toast-leave-active { position: absolute; }
</style>
