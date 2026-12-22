<script setup lang="ts">
/** 登录类页面的统一外框：左侧表单，右侧一页「正在写的纸」。 */
import { t } from '@/lib/i18n'
defineProps<{ title: string; sub?: string }>()
</script>

<template>
  <div class="frame scroll">
    <main>
      <div class="box">
        <img src="/icon.svg" width="40" height="40" alt="Gotion">
        <h1>{{ title }}</h1>
        <p v-if="sub" class="dim">{{ sub }}</p>
        <slot />
      </div>
    </main>
    <aside aria-hidden="true">
      <div class="sheet">
        <div class="em">🌿</div><h2>{{ t('把想法放在一个地方') }}</h2>
        <p>{{ t('文档、数据库、任务和团队讨论，写下来就能连在一起。') }}</p>
        <ul><li class="on">{{ t('多人同时编辑，断网也能继续写') }}</li><li class="on">{{ t('十一种视图看同一份数据') }}</li><li class="on">{{ t('任何操作都能撤销') }}</li></ul>
        <div class="cards"><i style="--c: var(--t-blue)" /><i style="--c: var(--t-yellow)" /><i style="--c: var(--t-green)" /></div>
      </div>
    </aside>
  </div>
</template>

<style scoped>
.frame { height: 100%; display: grid; grid-template-columns: minmax(380px, 1fr) 1.15fr; background: var(--bg); }
main { display: grid; place-items: center; padding: 48px 28px; }
.box { width: 100%; max-width: 340px; }
h1 { font-size: 26px; font-weight: 650; letter-spacing: -.02em; margin: 22px 0 6px; text-wrap: balance; }
.box > p { margin-bottom: 0; }
.box :deep(form) { margin-top: 26px; }
aside { background: var(--bg-side); display: grid; place-items: center; overflow: hidden; border-left: 1px solid var(--line); }
.sheet { width: min(480px, 76%); background: var(--bg); border-radius: 12px; box-shadow: var(--shadow-2); padding: 52px 56px 40px; transform: rotate(-1.2deg); }
.em { font-size: 44px; line-height: 1; }
h2 { font-size: 25px; font-weight: 700; letter-spacing: -.02em; margin: 16px 0 10px; text-wrap: balance; }
.sheet p { color: var(--fg-2); font-size: 15px; line-height: 1.7; }
ul { list-style: none; padding: 0; margin: 20px 0 26px; display: grid; gap: 9px; }
li { display: flex; align-items: center; gap: 10px; }
li::before { content: ""; width: 15px; height: 15px; border-radius: 4px; border: 1.5px solid var(--fg-4); flex: none; }
li.on::before { background: var(--accent) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 12 12' fill='none' stroke='white' stroke-width='2' stroke-linecap='round' stroke-linejoin='round'%3E%3Cpath d='m2.5 6.2 2.4 2.3 4.6-5'/%3E%3C/svg%3E") center/11px no-repeat; border-color: var(--accent); }
.cards { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; }
.cards i { height: 58px; border-radius: 8px; border: 1px solid var(--line); background: linear-gradient(var(--c) 0 0) 10px 12px/44% 8px no-repeat, linear-gradient(var(--line) 0 0) 10px 28px/68% 5px no-repeat, linear-gradient(var(--line) 0 0) 10px 40px/50% 5px no-repeat; }
@media (max-width: 900px) { .frame { grid-template-columns: 1fr; } aside { display: none; } }
</style>
