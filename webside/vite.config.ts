import { readFileSync } from 'node:fs'
import { fileURLToPath, URL } from 'node:url'
import vue from '@vitejs/plugin-vue'
import { defineConfig, type Plugin } from 'vite'

const backend = process.env.GOTION_BACKEND ?? 'http://127.0.0.1:8900'

/**
 * 图标面板要用的全部图标，压成一份纯数据：{ 名称: [图形, 别名] }。
 * 直接 import 整个图标库的话，界面自己用到的那两百个图标会被拆成同样多的小文件。
 */
function lucideSet(): Plugin {
  const dir = new URL('./node_modules/@lucide/vue/dist/esm/icons/', import.meta.url)
  return {
    name: 'gotion:lucide-set',
    resolveId: (id) => (id === 'virtual:lucide-set' ? '\0lucide-set' : null),
    async load(id) {
      if (id !== '\0lucide-set') return null
      const names = [...readFileSync(new URL('index.mjs', dir), 'utf8').matchAll(/default as (\w+) } from '\.\/([\w-]+)\.mjs'/g)]
      const out: Record<string, [unknown, string]> = {}
      await Promise.all(names.map(async ([, name, file]) => {
        const { __iconData: d } = (await import(new URL(`${file}.mjs`, dir).href)) as { __iconData?: { node: [string, Record<string, string>][]; aliases?: string[] } }
        if (d) out[name!] = [d.node.map(([tag, { key: _, ...a }]) => [tag, a]), (d.aliases ?? []).join(' ')]
      }))
      return `export default JSON.parse(${JSON.stringify(JSON.stringify(Object.fromEntries(Object.entries(out).sort(([a], [b]) => a.localeCompare(b)))))})`
    },
  }
}

export default defineConfig({
  plugins: [vue(), lucideSet()],
  resolve: { alias: { '@': fileURLToPath(new URL('./src', import.meta.url)) } },
  build: {
    target: 'es2022',
    chunkSizeWarningLimit: 900,
    rolldownOptions: {
      output: {
        // 首屏必用的合成几个大块，减少请求数；库的版本不变时浏览器可以一直用缓存
        codeSplitting: {
          groups: [
            { name: 'vue', test: /node_modules\/(@vue|vue|vue-router|@floating-ui)\// },
            { name: 'icons', test: /node_modules\/@lucide\/vue\// },
            { name: 'base', test: /src\/(lib|store|ui)\/|src\/router/ },
          ],
        },
      },
    },
  },
  server: {
    host: '0.0.0.0',
    port: Number(process.env.GOTION_WEB_PORT ?? 9700),
    strictPort: true,
    // 不改写 Host：后端靠 Origin 与 Host 一致来防跨站 WebSocket
    proxy: { '/api': { target: backend, ws: true, changeOrigin: false }, '/mcp': { target: backend, changeOrigin: false } },
  },
})
