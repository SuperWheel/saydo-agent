<script setup>
// 手机号登录：手机号 + 模拟验证码。演示环境不发真实短信，后端把验证码回显在页面上（demo_code）。
// 登录成功后后端写会话 cookie，App 接着走进入前人脸核身（EntryFace）；公众号绑定链接则直接完成绑定。
import { computed, onUnmounted, ref } from 'vue'
import { api } from '../api'

const props = defineProps({
  notice: { type: String, default: '' }, // 回到这一页的原因：会话失效
  purpose: { type: String, default: 'login' }, // bind：从公众号绑定链接过来，登录后完成绑定
})
const emit = defineEmits(['logged-in'])

const RESEND_S = 60
const phone = ref('')
const code = ref('')
const demoCode = ref('')
const countdown = ref(0)
const sending = ref(false)
const logging = ref(false)
const error = ref('')
let timer

const phoneOk = computed(() => /^1\d{10}$/.test(phone.value))
const desc = computed(() => (props.purpose === 'bind'
  ? '登录后自动完成公众号绑定，之后可以在公众号里直接和言行对话。'
  : '输入手机号和验证码即可登录，新手机号会自动创建一个演示账号。'))

onUnmounted(() => clearInterval(timer))

// 只留数字：手机号 11 位，验证码最多 8 位
function digitsOnly(e, max) {
  const v = e.target.value.replace(/\D/g, '').slice(0, max)
  e.target.value = v
  return v
}
const onPhone = (e) => { phone.value = digitsOnly(e, 11) }
const onCode = (e) => { code.value = digitsOnly(e, 8) }

function startCountdown() {
  countdown.value = RESEND_S
  clearInterval(timer)
  timer = setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) clearInterval(timer)
  }, 1000)
}

async function getCode() {
  if (sending.value || countdown.value > 0) return
  error.value = ''
  if (!phoneOk.value) { error.value = '手机号应为 1 开头的 11 位数字，请检查后重新输入。'; return }
  sending.value = true
  try {
    const r = await api.authSms(phone.value)
    demoCode.value = r.demo_code || ''
    startCountdown()
  } catch (e) {
    if (e.status === 400) error.value = '手机号格式不正确，请检查后重新输入。'
    else if (e.status === 429) error.value = '验证码发送过于频繁，请稍后再获取。'
    else error.value = `验证码没有发送成功：${e.message}`
  } finally {
    sending.value = false
  }
}

function fillDemoCode() {
  code.value = demoCode.value
  error.value = ''
}

async function login() {
  if (logging.value) return
  error.value = ''
  if (!phoneOk.value) { error.value = '手机号应为 1 开头的 11 位数字，请检查后重新输入。'; return }
  if (!code.value) { error.value = '请先获取并填写验证码。'; return }
  logging.value = true
  try {
    const r = await api.login(phone.value, code.value)
    emit('logged-in', r.user, !!r.created)
  } catch (e) {
    logging.value = false
    if (e.status === 401) error.value = '验证码不正确或已过期，请重新获取。'
    else if (e.status === 403) error.value = `${(e.message || '体验名额已满').replace(/[。.]$/, '')}，新手机号暂时无法注册，已注册的手机号仍可登录。`
    else if (e.status === 400) error.value = '手机号格式不正确，请检查后重新输入。'
    else if (e.status === 429) error.value = '尝试过于频繁，请稍后再试。'
    else error.value = `登录没有完成：${e.message}`
  }
}
</script>

<template>
  <div class="login" data-testid="login-phone">
    <header class="brand">
      <div class="name">言行 <small>AI 银行助手</small></div>
      <van-tag type="danger" plain size="mini">演示环境 · 模拟数据</van-tag>
    </header>

    <main class="body">
      <h1 class="title">手机号登录</h1>
      <p class="desc">{{ desc }}</p>
      <div v-if="notice" class="notice">{{ notice }}</div>

      <form class="form" @submit.prevent="login">
        <label class="label" for="login-phone">手机号</label>
        <input id="login-phone" class="input" type="tel" inputmode="numeric" autocomplete="tel" maxlength="11"
               placeholder="请输入 11 位手机号" :value="phone" @input="onPhone" />

        <label class="label" for="login-code">验证码</label>
        <div class="code-row">
          <input id="login-code" class="input" type="text" inputmode="numeric" autocomplete="one-time-code" maxlength="8"
                 placeholder="请输入验证码" :value="code" @input="onCode" />
          <van-button class="send" size="small" round plain type="danger" native-type="button"
                      :loading="sending" :disabled="countdown > 0" @click="getCode">
            {{ countdown > 0 ? `${countdown} 秒后可重新获取` : '获取验证码' }}
          </van-button>
        </div>

        <div v-if="demoCode" class="sms" data-testid="demo-sms">
          <span>演示环境模拟短信：验证码 <b>{{ demoCode }}</b></span>
          <button type="button" class="fill" @click="fillDemoCode">填入</button>
        </div>
        <p v-if="error" class="error" role="alert">{{ error }}</p>
        <button type="submit" hidden />
      </form>
    </main>

    <footer class="foot">
      <ul class="notes">
        <li>演示环境不发送真实短信，验证码直接显示在本页</li>
        <li>每个手机号是一个独立的演示账号，数据互不影响</li>
        <li>账户、流水等数据均为虚构，不涉及真实资金</li>
      </ul>
      <van-button block round type="danger" :loading="logging" loading-text="正在登录…" @click="login">登录</van-button>
    </footer>
  </div>
</template>

<style scoped>
.login {
  flex: 1; min-height: 0; display: flex; flex-direction: column; background: var(--surface); overflow-y: auto;
}
.brand {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
  padding: calc(14px + env(safe-area-inset-top)) var(--space-5) 0;
}
.name { font-size: 19px; font-weight: 700; color: var(--brand); line-height: 26px; letter-spacing: 0.5px; }
.name small { font-size: var(--fs-xs); color: var(--muted); font-weight: 400; margin-left: 6px; letter-spacing: 0; }
.body { flex: 1; display: flex; flex-direction: column; padding: 48px var(--space-5) 0; }
.title { margin: 0; font-size: 22px; font-weight: 700; color: var(--ink); }
.desc { margin: 10px 0 0; font-size: var(--fs-body); line-height: 1.6; color: var(--muted); }
.notice {
  align-self: flex-start; margin-top: var(--space-3); padding: 6px var(--space-3); border-radius: var(--radius-pill);
  background: var(--yellow-soft); color: var(--yellow-ink); font-size: var(--fs-xs);
}

.form { display: flex; flex-direction: column; margin-top: 28px; }
.label { font-size: var(--fs-sm); color: var(--ink-2); margin: 0 0 6px 4px; }
.label + .input, .code-row { margin-bottom: var(--space-4); }
.input {
  width: 100%; box-sizing: border-box; height: 46px; border: 1px solid transparent; background: var(--surface-2);
  border-radius: var(--radius-pill); padding: 0 var(--space-4); font-size: var(--fs-title); color: var(--ink);
  outline: none; min-width: 0; font-family: inherit; letter-spacing: 0.5px;
}
.input::placeholder { color: var(--faint); letter-spacing: 0; }
.input:focus { border-color: var(--line); background: var(--surface); }
.code-row { display: flex; gap: var(--space-2); align-items: center; }
.code-row .input { flex: 1; }
.send { flex-shrink: 0; height: 46px; min-width: 112px; padding: 0 var(--space-3); font-size: var(--fs-sm); }

.sms {
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
  padding: 10px var(--space-3); border-radius: var(--radius-sm); background: var(--surface-2);
  font-size: var(--fs-sm); color: var(--ink-2); line-height: 1.5;
}
.sms b { color: var(--ink); font-family: var(--font-mono); letter-spacing: 1px; }
.fill {
  flex-shrink: 0; border: 0; background: none; padding: 2px 4px; color: var(--brand);
  font: inherit; font-weight: 500; cursor: pointer;
}
.error { margin: var(--space-3) 0 0 4px; font-size: var(--fs-sm); line-height: 1.5; color: var(--red-ink); }

.foot { padding: var(--space-5) var(--space-5) calc(var(--space-5) + env(safe-area-inset-bottom)); }
.notes {
  list-style: none; margin: 0 0 var(--space-4); padding: 10px var(--space-3); border-radius: var(--radius-sm);
  background: var(--surface-2); font-size: var(--fs-xs); line-height: 1.7; color: var(--muted); text-align: left;
}
.notes li { position: relative; padding-left: 12px; }
.notes li::before { content: ''; position: absolute; left: 2px; top: 9px; width: 4px; height: 4px; border-radius: 50%; background: var(--faint); }
.foot .van-button { height: 46px; font-size: var(--fs-title); font-weight: 600; }
</style>
