<script setup>
import { computed, inject, onUnmounted, ref, watch } from 'vue'
import { showToast } from 'vant'
import { api } from '../../api'
import { icon } from '../../icons'
import { order as fetchOrder } from '../../sceneApi'

const props = defineProps({ card: { type: Object, required: true } })
const emit = defineEmits(['outcome'])
const scene = inject('scene', null)

const cur = ref(props.card)
const code = ref('')
const password = ref('')
const selectedFactor = ref('face')
const busy = ref('')
const message = ref('')
const ended = ref('')
const left = ref(null)
const doneOrder = ref('') // 已办完的原单号：显示「查看原单」，不引导重新下单
const undecided = ref(false) // 上一次提交网络中断、没拿到结果：服务端可能已办完
let expiryTimer

const isRed = computed(() => cur.value.level
  ? cur.value.level === 'RED'
  : !cur.value.factors.some((f) => f.factor === 'pay_password'))
const anyOne = computed(() => cur.value.mode === 'any')
const unavailablePassword = computed(() => cur.value.factors.find((f) => f.factor === 'pay_password' && f.available === false))
const availableFactors = computed(() => cur.value.factors.filter((f) => f.available !== false
  && (!isRed.value || f.factor !== 'pay_password')))
const active = computed(() => anyOne.value
  ? (availableFactors.value.find((f) => f.factor === selectedFactor.value) ?? availableFactors.value[0])
  : availableFactors.value.find((f) => !f.passed))
const alternate = computed(() => anyOne.value && availableFactors.value.find((f) => f.factor !== active.value?.factor))
const closed = computed(() => ended.value || props.card.closed_label || props.card.voided)
const expired = computed(() => left.value === 0)
const buttonType = computed(() => isRed.value ? 'danger' : 'warning')
const passwordReady = computed(() => /^[0-9]{6}$/.test(password.value))

function startExpiry(card) {
  if (card.expires_in_s == null) return
  clearInterval(expiryTimer)
  const deadline = card.deadline_at ?? Date.now() + card.expires_in_s * 1000
  const tick = () => {
    left.value = Math.max(0, Math.ceil((deadline - Date.now()) / 1000))
    if (expired.value) clearInterval(expiryTimer)
  }
  expiryTimer = setInterval(tick, 1000)
  tick()
}
if (!closed.value) startExpiry(props.card)
onUnmounted(() => clearInterval(expiryTimer))

function clearInputs() {
  password.value = ''
  code.value = ''
}

watch([closed, expired], ([isClosed, isExpired]) => {
  if (isClosed) clearInterval(expiryTimer)
  if (isClosed || isExpired) clearInputs()
})

function selectFactor(factor) {
  if (busy.value || closed.value || expired.value) return
  clearInputs()
  message.value = ''
  selectedFactor.value = factor
}

function finish(out, label) {
  ended.value = label
  emit('outcome', { ...out, closed_label: label })
}

async function verify() {
  const factor = active.value?.factor
  if (!factor || busy.value || closed.value || expired.value) return
  if (factor === 'sms' && code.value.length !== 6) return
  if (factor === 'pay_password' && !passwordReady.value) return

  busy.value = factor
  message.value = ''
  try {
    const value = factor === 'face' ? `face-ok:${cur.value.digest}` : factor === 'sms' ? code.value : password.value
    clearInputs()
    const out = await api.verify(cur.value.challenge_id, factor, value)
    if (out.status === 'awaiting_auth') {
      cur.value = out.card
      if (unavailablePassword.value && factor === 'pay_password') selectedFactor.value = 'face'
      message.value = out.message === unavailablePassword.value?.unavailable_reason ? '' : out.message || ''
      startExpiry(out.card)
    } else {
      finish(out, {
        expired: '验证已超时，请重新发起',
        invalidated: '验证已失效，请重新发起',
      }[out.status] || '验证流程已结束')
    }
  } catch (e) {
    if (e.status === 409 || e.status === 410) {
      await settleRejected(e)
    } else if (e.status === 404) {
      finish({ status: 'invalidated' }, '验证已失效，请重新发起')
    } else {
      if (!e.status || e.status >= 500) undecided.value = true
      message.value = '提交验证失败，请重试'
    }
  } finally {
    busy.value = ''
  }
}

// 409/410：可能是上一次提交其实已办完（响应丢了），不能直接说失效。
// 后端在错误里带原单号（err.ref）时读原单 H12：查得到就是已办完，给「查看原单」；查不到才算失效。
// 后端没有按动作读状态的接口；没带 ref 时，若上一次提交结果未定，提示去订单核对原单，不引导重新下单。
async function settleRejected(e) {
  if (e.ref) {
    try {
      const o = await fetchOrder(e.ref)
      if (o?.order_id) {
        doneOrder.value = o.order_id
        finish({ status: 'succeeded' }, '这笔已办理完成')
        return
      }
    } catch { /* 查不到原单：按下面的规则处理 */ }
  }
  if (undecided.value) {
    finish({ status: 'unknown' }, '这笔可能已办理完成，请先查看订单，不要重新下单')
    return
  }
  finish({ status: 'invalidated' }, '验证已失效，请重新发起')
}

function openDone() {
  if (doneOrder.value) scene?.openOrder?.(doneOrder.value)
  else scene?.openOrders?.()
}

async function cancel() {
  if (busy.value || closed.value) return
  busy.value = 'cancel'
  clearInputs()
  try {
    const out = await api.cancel(cur.value.action_id)
    finish(out, '已取消验证')
  } catch (e) {
    showToast(e.message)
  } finally {
    busy.value = ''
  }
}

const factorNames = { face: '人脸识别', sms: '短信验证码', pay_password: '支付密码' }
</script>

<template>
  <div class="card auth" :class="{ closed: closed || expired }" data-testid="auth-card">
    <div class="card-title">
      <span>{{ isRed ? '强验证（模拟）' : '银行安全验证（模拟）' }}</span>
      <van-tag :type="buttonType" size="medium">
        <IconText :text="`${isRed ? '🔴' : '🟡'} ${anyOne ? '任选一种验证' : '两步验证'}`" />
      </van-tag>
    </div>
    <div class="summary">{{ cur.summary }}</div>
    <div v-if="closed" class="done-mask">{{ typeof closed === 'string' ? closed : '验证已失效，请重新发起' }}</div>
    <div v-if="ended && (doneOrder || ended.startsWith('这笔可能'))" class="auth-actions">
      <van-button plain size="mini" data-testid="auth-open-order" @click="openDone">{{ doneOrder ? '查看原单' : '查看订单' }}</van-button>
    </div>
    <template v-else>
      <div v-for="f in anyOne ? [active].filter(Boolean) : cur.factors" :key="f.factor" class="row step">
        <span class="k">{{ f.label }}</span>
        <span class="v" :class="{ ok: f.passed }">{{ f.passed ? '已通过' : '待完成' }}</span>
      </div>
      <div v-if="expired" class="done-mask" role="status">验证已超时，请重新发起</div>
      <template v-else>
        <van-button v-if="active?.factor === 'face'" block size="small" :type="buttonType" plain
                    :loading="busy === 'face'" :disabled="!!busy"
                    :icon="icon('face-id', 'contact')" @click="verify">模拟人脸识别</van-button>
        <template v-else-if="active?.factor === 'sms'">
          <div v-if="cur.sms_preview" class="sms">
            <div class="sms-label">模拟短信（演示环境直接显示）</div>
            {{ cur.sms_preview }}
          </div>
          <form class="factor-input" @submit.prevent="verify">
            <van-field v-model="code" type="digit" maxlength="6" placeholder="输入 6 位验证码"
                       autocomplete="one-time-code" :disabled="!!busy" />
            <van-button native-type="submit" size="small" :type="buttonType" :loading="busy === 'sms'"
                        :disabled="!!busy || code.length !== 6">提交</van-button>
          </form>
        </template>
        <form v-else-if="active?.factor === 'pay_password'" class="factor-input" @submit.prevent="verify">
          <input v-model="password" class="password" type="password" inputmode="numeric" maxlength="6"
                 aria-label="支付密码" placeholder="输入 6 位演示支付密码" autocomplete="off" spellcheck="false"
                 :disabled="!!busy" />
          <van-button native-type="submit" size="small" :type="buttonType" :loading="busy === 'pay_password'" loading-text="正在验证支付密码"
                      :disabled="!!busy || !passwordReady">验证支付密码</van-button>
        </form>
        <div v-if="unavailablePassword" class="auth-message" role="status">
          {{ unavailablePassword.unavailable_reason || '尚未配置演示支付密码，请使用人脸识别继续。' }}
        </div>
        <div v-if="message" class="auth-message" role="status">{{ message }}</div>
      </template>
      <div v-if="!expired" class="auth-actions">
        <van-button v-if="alternate" plain size="mini" :data-testid="`auth-use-${alternate.factor}`"
                    :disabled="!!busy" @click="selectFactor(alternate.factor)">改用{{ factorNames[alternate.factor] }}</van-button>
        <van-button plain size="mini" data-testid="auth-cancel" :loading="busy === 'cancel'" :disabled="!!busy"
                    @click="cancel">取消验证</van-button>
      </div>
      <div v-if="!expired" class="meta">
        还可尝试 {{ cur.attempts_left }} 次<span v-if="left != null"> · 剩余 {{ left }} 秒</span>
      </div>
    </template>
  </div>
</template>

<style scoped>
.summary { font-size: var(--fs-body); line-height: 1.55; margin-bottom: 6px; }
.step .ok { color: var(--green-ink); font-weight: 600; }
.auth .van-button--block { margin-top: 10px; }
.sms { background: var(--surface-2); border-radius: var(--radius-sm); padding: 10px var(--space-3); font-size: var(--fs-sm); line-height: 1.6; margin-top: 10px; }
.sms-label { color: var(--muted); font-size: var(--fs-2xs); margin-bottom: var(--space-1); }
.factor-input { display: flex; align-items: center; gap: var(--space-2); margin-top: var(--space-2); }
.factor-input .van-field { flex: 1; background: var(--surface-2); border-radius: var(--radius-sm); padding: 6px 10px; }
.password { flex: 1; min-width: 0; box-sizing: border-box; height: 34px; padding: 0 10px; border: 1px solid var(--line);
  border-radius: var(--radius-sm); background: var(--surface-2); color: var(--ink); font: inherit; }
.password::placeholder { color: var(--muted); font-size: var(--fs-sm); }
.auth-actions { display: flex; justify-content: flex-end; gap: var(--space-2); margin-top: var(--space-2); }
.auth-message { margin-top: var(--space-2); font-size: var(--fs-sm); color: var(--muted); }
</style>
