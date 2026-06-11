import { createApp } from 'vue'
import { createPinia } from 'pinia'
import ElementPlus from 'element-plus'
import * as ElementPlusIconsVue from '@element-plus/icons-vue'
import 'element-plus/dist/index.css'
import 'element-plus/theme-chalk/dark/css-vars.css'
import router from './router/index.js'
import App from './App.vue'
import i18n, { elementLocales, currentLocale } from './i18n/index.js'
import { useTableStore } from './stores/tableStore.js'
import { useDarkMode } from './composables/useDarkMode.js'

const { initDarkMode } = useDarkMode()
initDarkMode()

const app = createApp(App)
const pinia = createPinia()

app.use(pinia)
app.use(i18n)
app.use(ElementPlus, { locale: elementLocales[currentLocale.value] || elementLocales['zh-CN'] })
app.use(router)

// 注册所有图标
for (const [name, comp] of Object.entries(ElementPlusIconsVue)) {
  app.component(name, comp)
}

// 路由就绪后初始化数据
router.isReady().then(async () => {
  const store = useTableStore()
  await store.fetchTables()

  // 根据路由参数决定初始表
  const route = router.currentRoute.value
  if (route.params.id) {
    await store.switchTable(Number(route.params.id))
  } else if (store.allTables.length > 0) {
    // 默认选择第一个表
    const first = store.allTables[0]
    router.replace(`/table/${first.id}`)
    await store.switchTable(first.id)
  }
})

// 路由变化时切换表
router.afterEach((to) => {
  if (to.params.id) {
    const store = useTableStore()
    const id = Number(to.params.id)
    if (store.currentTableId !== id) {
      store.switchTable(id)
    }
  }
})

app.mount('#app')
