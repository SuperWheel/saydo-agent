// 端到端测试（演示主线）：只跑规则模式，不调模型、不花 API 费用。
// 自己起一套前后端（默认 8765 / 5174），不碰 make dev 的 8000 / 5173，也不读仓库根目录的 .env。
// 多个 worktree 同时跑：各自设 E2E_API_PORT / E2E_WEB_PORT 换端口；数据库目录按 worktree 路径区分，互不干扰。
import { createHash } from 'node:crypto'
import { existsSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { defineConfig, devices } from '@playwright/test'
import { demoPayPasswordHash } from './e2e/demo-pay-password.js'

const API_PORT = Number(process.env.E2E_API_PORT || 8765)
const WEB_PORT = Number(process.env.E2E_WEB_PORT || 5174)
// 临时目录（e2e.db、empty.env）：E2E_TMP_DIR 可直接指定；默认按本 worktree 路径的短哈希 + 后端端口区分，
// 不同 worktree、同一 worktree 换端口跑，各用各的数据库，一边重置演示数据不会让另一边的登录凭证失效。
const worktreeKey = createHash('sha1').update(fileURLToPath(new URL('.', import.meta.url))).digest('hex').slice(0, 8)
const tmp = process.env.E2E_TMP_DIR || join(tmpdir(), `saydo-e2e-${worktreeKey}-${API_PORT}`)
mkdirSync(tmp, { recursive: true })
const envFile = join(tmp, 'empty.env') // 空配置文件：SAYDO_ENV_FILE 指到这里，真实 .env 不会被读到
writeFileSync(envFile, '')

const API_BASE = `http://127.0.0.1:${API_PORT}`
const apiPython = process.platform === 'win32' ? '.venv/Scripts/python.exe' : '.venv/bin/python'
const apiRunner = existsSync(new URL(`../api/${apiPython}`, import.meta.url))
  ? `"${apiPython}" -m uvicorn` : 'uv run uvicorn'

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  workers: 1, // 前后端只有一套，每个用例开头都重置演示数据，不能并行
  retries: 0,
  timeout: 60_000,
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: {
    baseURL: `http://127.0.0.1:${WEB_PORT}`,
    viewport: { width: 430, height: 900 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{
    name: 'chromium',
    // E2E_CHROME=1 改用本机安装的 Google Chrome（Playwright 自带的 Chromium 下载不下来时）
    use: { ...devices['Desktop Chrome'], viewport: { width: 430, height: 900 }, ...(process.env.E2E_CHROME ? { channel: 'chrome' } : {}) },
  }],
  webServer: [
    {
      command: `${apiRunner} app.main:app --host 127.0.0.1 --port ${API_PORT}`,
      cwd: '../api',
      url: `${API_BASE}/api/health`,
      reuseExistingServer: false,
      timeout: 120_000,
      env: {
        SAYDO_ENV_FILE: envFile,
        DATABASE_URL: `sqlite:///${join(tmp, 'e2e.db')}`,
        LLM_ENABLED: 'false',
        LLM_API_KEY: '',
        DEEPSEEK_API_KEY: '',
        ZHIPUAI_API_KEY: '',
        GLM_API_KEY: '',
        ADMIN_PASSWORD: '',
        DEMO_MODE: 'true',
        DEMO_PAY_PASSWORD_HASH: demoPayPasswordHash,
        PAYMENT_AGREEMENT_PRESIGNED: 'true', // 原有用例不走《支付服务协议》；协议流程的用例自己先撤回签署
        DEMO_DATE: '2026-10-30', // 和一键启动一样按演示日期跑：月初那天「这个月」还没有流水，报告卡用例会失败
      },
    },
    {
      command: `node node_modules/vite/bin/vite.js --port ${WEB_PORT} --strictPort`,
      url: `http://127.0.0.1:${WEB_PORT}`,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { API_BASE, WEB_HOST: '127.0.0.1' },
    },
  ],
})
