import { createApp } from 'vue'
import App from './App.vue'
import { localeReady } from './lib/i18n'
import { router } from './router'
import { vTip } from './ui/floating'
import './styles/base.css'

// 输入法选字时按的回车、方向键不是给界面的。Safari 在组字结束后才发回车，只能靠 229 认出来。正文编辑器自己会处理
addEventListener('keydown', (e) => { if ((e.isComposing || e.keyCode === 229) && !(e.target as Element).closest?.('.ProseMirror')) e.stopImmediatePropagation() }, true)

await localeReady
createApp(App).use(router).directive('tip', vTip).mount('#app')
if (import.meta.env.PROD && 'serviceWorker' in navigator) addEventListener('load', () => void navigator.serviceWorker.register('/sw.js'))
