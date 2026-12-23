import { createApp } from 'vue'
import App from './App.vue'
import { localeReady } from './lib/i18n'
import { router } from './router'
import { vTip } from './ui/floating'
import './styles/base.css'

// iPhone / iPad 点进小于 16px 的输入框会把整页放大，离开后也不还原。限制的只是自动放大，双指缩放照常
if (/iP(hone|ad|od)/.test(navigator.userAgent) || (navigator.platform === 'MacIntel' && navigator.maxTouchPoints > 1)) document.querySelector<HTMLMetaElement>('meta[name=viewport]')!.content += ', maximum-scale=1'
// 输入法选字时按的回车、方向键不是给界面的。Safari 在组字结束后才发回车，只能靠 229 认出来。正文编辑器自己会处理
addEventListener('keydown', (e) => { if ((e.isComposing || e.keyCode === 229) && !(e.target as Element).closest?.('.ProseMirror')) e.stopImmediatePropagation() }, true)

await localeReady
createApp(App).use(router).directive('tip', vTip).mount('#app')
if (import.meta.env.PROD && 'serviceWorker' in navigator) {
  addEventListener('load', async () => {
    const sw = navigator.serviceWorker
    await sw.register('/sw.js').catch(() => {})
    if (!sw.controller) await new Promise((r) => sw.addEventListener('controllerchange', r, { once: true }))
    // 它接管之前就下载好的文件没经过它，不补存的话断网后打开就是空白
    sw.controller?.postMessage(['/', ...performance.getEntriesByType('resource').map((r) => new URL(r.name)).filter((u) => u.origin === location.origin && u.pathname.startsWith('/assets/')).map((u) => u.pathname)])
  })
}
