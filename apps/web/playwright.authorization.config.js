// npm run e2e:authorization：使用真实测试后端和一次性演示密码。服务仅监听本机。
import { defineConfig } from '@playwright/test'
import { randomInt } from 'node:crypto'
import { spawnSync } from 'node:child_process'
import { existsSync, mkdtempSync, rmSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const web = dirname(fileURLToPath(import.meta.url))
const project = process.env.SAYDO_E2E_PROJECT || resolve(web, '../..')
const api = join(project, 'apps/api')
const frontend = join(project, 'apps/web')
const venv = join(api, '.venv', process.platform === 'win32' ? 'Scripts/python.exe' : 'bin/python')
const python = existsSync(venv) ? venv : 'uv'
const prefix = existsSync(venv) ? [] : ['run', 'python']
const apiBase = 'http://127.0.0.1:19185'
const webBase = 'http://127.0.0.1:19184'

// 测试 worker 继承临时密码，两个服务均清除该变量。校验值由后端自己的函数生成。
if (!process.env.SAYDO_E2E_TMP) {
  process.env.SAYDO_E2E_PIN = String(randomInt(0, 1000000)).padStart(6, '0')
  const root = mkdtempSync(join(tmpdir(), 'saydo-auth-e2e-'))
  process.env.SAYDO_E2E_TMP = root
  process.on('exit', () => rmSync(root, { recursive: true, force: true, maxRetries: 3 }))
}
const empty = { SAYDO_E2E_PIN: '' }
const tmp = process.env.SAYDO_E2E_TMP
const hash = spawnSync(python, [...prefix, '-c',
  'import sys; from app.auth.pay_password import make_verifier; print(make_verifier(1, sys.stdin.read()))'], {
  cwd: api, input: process.env.SAYDO_E2E_PIN, encoding: 'utf8', env: { ...process.env, ...empty },
})
if (hash.status !== 0) throw new Error('测试后端无法生成一次性支付密码校验值')
const runPython = ['"' + python + '"', ...prefix, '-m', 'uvicorn'].join(' ')

export default defineConfig({
  testDir: './e2e',
  testMatch: 'authorization.live.js',
  workers: 1,
  retries: 0,
  reporter: 'list',
  use: {
    baseURL: webBase,
    channel: process.env.E2E_CHROME ? 'chrome' : undefined,
    viewport: { width: 430, height: 900 },
    trace: 'off', screenshot: 'off', video: 'off',
  },
  webServer: [
    {
      command: runPython + ' app.main:app --host 127.0.0.1 --port 19185',
      cwd: api, url: apiBase + '/api/health',
      env: { ...empty, SAYDO_ENV_FILE: join(tmp, 'empty.env'), DATABASE_URL: 'sqlite:///' + join(tmp, 'bank.db'),
        DEMO_USER_ID: '1', DEMO_MODE: 'true', DEMO_DATE: '2026-10-30', LLM_ENABLED: 'false',
        PAYMENT_AGREEMENT_PRESIGNED: 'true', ADMIN_PASSWORD: '', DEMO_PAY_PASSWORD_HASH: hash.stdout.trim() },
    },
    {
      command: 'node node_modules/vite/bin/vite.js --host 127.0.0.1 --port 19184 --strictPort',
      cwd: frontend, url: webBase, env: { ...empty, API_BASE: apiBase },
    },
  ],
})
