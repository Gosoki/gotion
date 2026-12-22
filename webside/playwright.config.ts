import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

/** 端到端测试：起一个用临时数据目录的后端，直接提供 dist 里的生产构建。先 npm run build。
 *  默认用 Chromium；E2E_BROWSER=webkit（Safari 内核）或 firefox 换浏览器。 */
const port = 8977
process.env.E2E_STAMP ??= Date.now().toString(36)  // 用例失败会重启 worker，账号后缀不能跟着变，否则后面登录第一个账号的用例会连带失败
const engine = (process.env.E2E_BROWSER ?? 'chromium') as 'chromium' | 'webkit' | 'firefox'
export default defineConfig({
  testDir: 'e2e',
  timeout: 40_000,
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: { ...devices[({ chromium: 'Desktop Chrome', webkit: 'Desktop Safari', firefox: 'Desktop Firefox' })[engine]], channel: undefined, deviceScaleFactor: 1, baseURL: `http://localhost:${port}`, locale: 'zh-CN', timezoneId: 'Asia/Tokyo', actionTimeout: 8_000, trace: 'retain-on-failure', 
    ...{
      chromium: { permissions: ['clipboard-read', 'clipboard-write', 'microphone'], launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] } },
      // 这两种浏览器里，经过 Service Worker 的请求没法模拟回复
      firefox: { serviceWorkers: 'block' as const, launchOptions: { firefoxUserPrefs: { 'media.navigator.streams.fake': true, 'media.navigator.permission.disabled': true } } },
      webkit: { serviceWorkers: 'block' as const },
    }[engine],
  },
  webServer: {
    command: '../backend/.venv/bin/python ../backend/main.py',
    url: `http://localhost:${port}/api/health`,
    env: { GOTION_PORT: String(port), GOTION_DATA_DIR: mkdtempSync(join(tmpdir(), 'gotion-e2e-')), GOTION_LEGACY_DB: '/nonexistent' },
    reuseExistingServer: false,
  },
})
