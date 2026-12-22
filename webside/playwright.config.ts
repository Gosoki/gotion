import { mkdtempSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { defineConfig, devices } from '@playwright/test'

/** 端到端测试：起一个用临时数据目录的后端，直接提供 dist 里的生产构建。先 npm run build。 */
const port = 8977
export default defineConfig({
  testDir: 'e2e',
  timeout: 40_000,
  fullyParallel: false,
  workers: 1,
  reporter: 'list',
  use: { ...devices['Desktop Chrome'], channel: undefined, baseURL: `http://localhost:${port}`, locale: 'zh-CN', timezoneId: 'Asia/Tokyo', actionTimeout: 8_000, trace: 'retain-on-failure', permissions: ['clipboard-read', 'clipboard-write', 'microphone'], launchOptions: { args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream'] } },
  webServer: {
    command: '../backend/.venv/bin/python ../backend/main.py',
    url: `http://localhost:${port}/api/health`,
    env: { GOTION_PORT: String(port), GOTION_DATA_DIR: mkdtempSync(join(tmpdir(), 'gotion-e2e-')), GOTION_LEGACY_DB: '/nonexistent' },
    reuseExistingServer: false,
  },
})
