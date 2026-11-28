<script setup>
// 手机号登录：手机号 + 模拟验证码。演示环境不发真实短信，后端把验证码回显在页面上（demo_code）。
// 登录成功后后端写会话 cookie，App 接着走进入前人脸核身（EntryFace）；公众号绑定链接则直接完成绑定。
import { computed, onUnmounted, ref } from 'vue'
import { api } from '../api'
import { iconUrl } from '../icons'
import AuthShell from './AuthShell.vue'

const props = defineProps({
  notice: { type: String, default: '' }, // 回到这一页的原因：会话失效
  purpose: { type: String, default: 'login' }, // bind：从公众号绑定链接过来，登录后完成绑定
})
const emit = defineEmits(['logged-in'])

const RESEND_S = 60
const phone = ref('') // 只存数字，显示时按 3-4-4 分组
const code = ref('')
const demoCode = ref('')
const demoTtlMin = ref(5)
const sentOnce = ref(false)
const countdown = ref(0)
const sending = ref(false)
const logging = ref(false)
// 页面上同一时间只有一条错误：field 为 phone / code 时显示在字段下方，为空时显示在卡头下方
const error = ref({ field: '', text: '' })
const full = ref('') // 403 名额已满：卡头下方黄色提示
let timer

const isBind = computed(() => props.purpose === 'bind')
const phoneOk = computed(() => /^1\d{10}$/.test(phone.value))
const ready = computed(() => phoneOk.value && code.value.length > 0)
const codeFilled = computed(() => !!demoCode.value && code.value === demoCode.value)
const sendLabel = computed(() => {
  if (countdown.value > 0) return `${countdown.value} 秒后重新获取`
  if (sending.value) return '正在获取…'
  return sentOnce.value ? '重新获取' : '获取验证码'
})

onUnmounted(() => clearInterval(timer))

const setError = (text, field = '') => { error.value = { field, text } }
const clearError = () => { error.value = { field: '', text: '' }; full.value = '' }

// 手机号输入：只留数字、最多 11 位，显示成「138 0000 1234」，光标停在原来那个数字后面
const formatPhone = (d) => [d.slice(0, 3), d.slice(3, 7), d.slice(7, 11)].filter(Boolean).join(' ')
function onPhone(e) {
  const el = e.target
  const caret = el.selectionStart ?? el.value.length
  const before = el.value.slice(0, caret).replace(/\D/g, '').length
  const digits = el.value.replace(/\D/g, '').slice(0, 11)
  phone.value = digits
  const shown = formatPhone(digits)
  el.value = shown
  let pos = 0
  for (let n = 0; pos < shown.length && n < before; pos += 1) if (/\d/.test(shown[pos])) n += 1
  if (document.activeElement === el) el.setSelectionRange(pos, pos)
  if (error.value.field === 'phone') clearError()
}
function onCode(e) {
  const v = e.target.value.replace(/\D/g, '').slice(0, 8)
  e.target.value = v
  code.value = v
  if (error.value.field === 'code') clearError()
}

function startCountdown() {
  countdown.value = RESEND_S
  clearInterval(timer)
  timer = setInterval(() => {
    countdown.value -= 1
    if (countdown.value <= 0) clearInterval(timer)
  }, 1000)
}
function stopCountdown() {
  clearInterval(timer)
  countdown.value = 0
}

const PHONE_HINT = '手机号应为 1 开头的 11 位数字，请检查后重新输入。'

async function getCode() {
  if (sending.value || countdown.value > 0) return
  clearError()
  if (!phoneOk.value) { setError(PHONE_HINT, 'phone'); return }
  sending.value = true
  try {
    const r = await api.authSms(phone.value)
    demoCode.value = r.demo_code || ''
    demoTtlMin.value = Math.max(1, Math.round((r.ttl_s || 300) / 60))
    sentOnce.value = true
    startCountdown()
  } catch (e) {
    if (e.status === 400) setError('手机号格式不正确，请检查后重新输入。', 'phone')
    else if (e.status === 429) setError('验证码发送过于频繁，请稍后再获取。')
    else setError(`验证码没有发送成功：${e.message}`)
  } finally {
    sending.value = false
  }
}

function fillDemoCode() {
  code.value = demoCode.value
  if (error.value.field === 'code') clearError()
}

async function login() {
  if (logging.value) return
  clearError()
  if (!phoneOk.value) { setError(PHONE_HINT, 'phone'); return }
  if (!code.value) { setError('请先获取并填写验证码。', 'code'); return }
  logging.value = true
  try {
    const r = await api.login(phone.value, code.value)
    emit('logged-in', r.user, !!r.created)
  } catch (e) {
    logging.value = false
    if (e.status === 401) {
      setError('验证码不正确或已过期，请重新获取。', 'code')
      stopCountdown() // 验证码已作废，按钮立即变成「重新获取」
    } else if (e.status === 403) full.value = `${(e.message || '体验名额已满').replace(/[。.]$/, '')}。`
    else if (e.status === 400) setError('手机号格式不正确，请检查后重新输入。', 'phone')
    else if (e.status === 429) setError('尝试过于频繁，请稍后再试。')
    else setError(`登录没有完成：${e.message}`)
  }
}
</script>

<template>
  <AuthShell data-testid="login-phone">
    <div class="intro">
      <h1 class="title">{{ isBind ? '绑定公众号' : '登录言行' }}</h1>
      <p class="desc">
        {{ isBind
          ? '登录后，这个微信号会绑定到你的言行账号。之后在公众号里发消息，言行就能查你的账户。'
          : '新手机号会自动创建一个独立的演示账号。' }}
      </p>
    </div>

    <form class="auth-card is-brand" novalidate @submit.prevent="login">
      <div class="auth-hd">
        <span class="ti">
          <span class="ico"><img :src="iconUrl(isBind ? 'shield-check' : 'face-id')" alt="" /></span>
          <span>{{ isBind ? '登录并绑定' : '手机号登录' }}</span>
        </span>
        <span class="lab">{{ isBind ? '绑定链接' : '演示账号' }}</span>
      </div>

      <div v-if="full" class="auth-callout is-yellow top-tip" role="alert">
        <b>{{ full }}</b>新手机号暂时无法注册，已经注册过的手机号仍然可以登录。
      </div>
      <div v-else-if="notice" class="auth-callout is-yellow top-tip" role="status">{{ notice }}</div>
      <div v-if="error.text && !error.field" class="auth-callout is-red top-tip" role="alert">{{ error.text }}</div>

      <label class="lbl" for="login-phone">手机号</label>
      <input id="login-phone" class="inp" :class="{ err: error.field === 'phone' }" type="tel" inputmode="numeric"
             autocomplete="tel" maxlength="13" placeholder="请输入 11 位手机号" :value="formatPhone(phone)"
             :aria-invalid="error.field === 'phone' || undefined"
             :aria-describedby="error.field === 'phone' ? 'login-error' : undefined" @input="onPhone" />
      <div v-if="error.field === 'phone'" id="login-error" class="auth-callout is-red field-tip" role="alert">{{ error.text }}</div>

      <label class="lbl lbl-2" for="login-code">验证码</label>
      <div class="code-row">
        <input id="login-code" class="inp" :class="{ err: error.field === 'code' }" type="text" inputmode="numeric"
               autocomplete="one-time-code" maxlength="8" placeholder="请输入验证码" :value="code"
               :aria-invalid="error.field === 'code' || undefined"
               :aria-describedby="error.field === 'code' ? 'login-error' : undefined" @input="onCode" />
        <button type="button" class="auth-btn is-ghost send" :disabled="sending || countdown > 0" @click="getCode">
          {{ sendLabel }}
        </button>
      </div>
      <div v-if="error.field === 'code'" id="login-error" class="auth-callout is-red field-tip" role="alert">{{ error.text }}</div>

      <button type="submit" class="auth-btn is-primary is-block submit" :class="{ dim: !ready }" :disabled="logging">
        {{ logging ? '正在登录…' : isBind ? '登录并绑定' : '登录' }}
      </button>
      <div v-if="isBind" class="auth-meta">绑定链接 10 分钟内有效，只能使用一次。一个微信号只绑定一个言行账号，重新绑定会替换原来的账号。</div>
      <div class="auth-meta">演示环境不发送真实短信，账户与交易数据均为虚构。演示账号只凭手机号登录，请勿填写真实信息。</div>
    </form>

    <div v-if="demoCode" class="auth-callout is-plain sms" data-testid="demo-sms">
      <span>模拟短信 · {{ demoTtlMin }} 分钟内有效：验证码 <b class="sms-code">{{ demoCode }}</b></span>
      <button type="button" class="auth-btn is-ghost fill" :class="{ filled: codeFilled }" @click="fillDemoCode">
        {{ codeFilled ? '已填入' : '填入' }}
      </button>
    </div>
  </AuthShell>
</template>

<style scoped>
.intro { display: flex; flex-direction: column; gap: 6px; padding: 32px var(--space-1) var(--space-5); }
.title { margin: 0; font-size: 22px; line-height: 30px; font-weight: 700; color: var(--ink); }
.desc { margin: 0; font-size: var(--fs-body); line-height: 21px; color: var(--muted); }

.top-tip { margin-bottom: 14px; }
.top-tip b { font-weight: 600; }
.field-tip { margin-top: 10px; }

.lbl { display: block; font-size: var(--fs-sm); line-height: 20px; color: var(--ink-2); margin: 0 0 6px var(--space-1); }
.lbl-2 { margin-top: 14px; }
.inp {
  width: 100%; height: 44px; box-sizing: border-box; border: 1px solid transparent; background: var(--surface-2);
  border-radius: var(--radius-pill); padding: 0 var(--space-4); font: inherit; font-size: 16px; color: var(--ink);
  outline: none; min-width: 0;
}
.inp::placeholder { color: var(--faint); }
.inp:focus { border-color: var(--line); background: var(--surface); }
.inp.err { border-color: var(--red); background: var(--surface); }

.code-row { display: flex; gap: var(--space-2); }
.code-row .inp { flex: 1; }
.auth-btn.send { flex: none; height: 44px; padding: 0 var(--space-4); border-radius: var(--radius-pill); }
.auth-btn.send:disabled { color: var(--faint); background: var(--surface-2); border-color: transparent; }

.auth-btn.submit { height: 44px; margin-top: 18px; font-size: 15px; border-radius: var(--radius-pill); }
.auth-btn.submit.dim, .auth-btn.submit:disabled { opacity: 0.4; }

.auth-callout.sms {
  margin-top: var(--space-3); background: var(--surface);
  display: flex; align-items: center; justify-content: space-between; gap: var(--space-2);
}
.sms-code { letter-spacing: 2px; font-variant-numeric: tabular-nums; }
.auth-btn.fill { flex: none; height: 28px; padding: 0 10px; font-size: var(--fs-xs); border-radius: var(--radius-pill); }
.auth-btn.fill.filled { color: var(--faint); }
</style>
