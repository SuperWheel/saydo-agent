<script setup>
// 资料分享面板（规范 §6.3，H13 + H14）：DisclosureCard 用它，场景卡也可以内嵌。
// 只显示 H13 返回的脱敏标识（masked_label），只提交档案引用和字段 key，不显示也不提交明文。
// 同一次操作网络重试复用 request_id；载荷变了（换地址、开关字段）或服务端已明确拒绝，下一次用新的。
// 结束时 emit('done', { grant_ref, expires_at } | { withheld: true })。
// 所选档案、字段开关、在途标记、待重试的 request_id、待投递结果都存在卡片对象上：锁屏重进、组件重新挂载后恢复；
// 请求在途时组件被卸载，结果先放进 card._disclosure_undelivered，由挂载着的面板发出并清掉，只投递一次。
import { computed, onMounted, ref, watch } from 'vue'
import { disclose, newRequestId, profileRefs } from '../../sceneApi'
import { deadlineOf } from '../../scenes/ttl'

const props = defineProps({ card: { type: Object, required: true }, disabled: { type: Boolean, default: false } })
const emit = defineEmits(['done'])

const uid = `dsc-${Math.random().toString(36).slice(2, 8)}`
const KIND = {
  address: { pick: '选择地址', none: '你还没有已核验的地址，这一单无法配送。可以只浏览候选。' },
  passenger: { pick: '选择乘客', none: '你还没有已核验的乘客信息，这一单无法出票。可以只浏览候选。' },
}
const kind = computed(() => KIND[props.card.kind] || KIND.address)

const state = ref('loading') // loading | ready | error
const items = ref([])
const subject = computed({
  get: () => props.card._disclosure_subject ?? (props.card.subject_ref || ''),
  set: (v) => { props.card._disclosure_subject = v },
})
const fields = computed(() => props.card.fields || [])
if (!props.card._disclosure_on) {
  props.card._disclosure_on = Object.fromEntries(fields.value.filter((f) => !f.required).map((f) => [f.key, true]))
}
const on = props.card._disclosure_on
const busy = computed({ // allow | deny
  get: () => props.card._disclosure_busy || '',
  set: (v) => { props.card._disclosure_busy = v },
})
const error = ref('')
// 上一次没拿到结果的请求 { sig, id }：存在卡片对象上，锁屏重进、组件重新挂载后重试仍复用同一个 request_id
const pendingReq = {
  get: () => props.card._disclosure_pending || null,
  set: (v) => { props.card._disclosure_pending = v },
}

const verified = computed(() => items.value.filter((i) => i.verified))
const canAgree = computed(() => !!subject.value && verified.value.some((i) => i.ref === subject.value))

async function load() {
  state.value = 'loading'
  try {
    const r = await profileRefs(props.card.kind)
    items.value = r.items || []
    if (!verified.value.some((i) => i.ref === subject.value)) subject.value = verified.value.length === 1 ? verified.value[0].ref : ''
    state.value = 'ready'
  } catch {
    state.value = 'error'
  }
}
onMounted(load)

watch(() => props.card._disclosure_undelivered, (r) => {
  if (!r) return
  props.card._disclosure_undelivered = null
  emit('done', r)
}, { immediate: true, flush: 'post' })

function toggle(key) {
  if (busy.value || props.disabled) return
  on[key] = !on[key]
}

async function submit(allow) {
  if (busy.value || props.disabled) return
  // H13 没成功返回时不知道本人有没有档案，「不分享」也不能按本地 withheld 结束（同一 scope 已有的授权要靠 H14 撤销）
  if (state.value !== 'ready') return
  if (allow && !canAgree.value) return
  // 拒绝也要发合法载荷（后端 fields 至少一个、subject_ref 必填且须是本人档案）：发必需字段和已选或第一条已核验档案。
  // H13 成功返回、一条已核验档案都没有时后端只会 404/422，不调 H14，本地直接按不分享结束
  const subjectRef = allow ? subject.value : (canAgree.value ? subject.value : verified.value[0]?.ref)
  if (!allow && !subjectRef) {
    props.card._disclosure_undelivered = { withheld: true }
    return
  }
  const body = {
    recipient: props.card.recipient,
    purpose: props.card.purpose,
    fields: fields.value.filter((f) => f.required || (allow && on[f.key])).map((f) => f.key),
    subject_ref: subjectRef,
    context_ref: props.card.context_ref,
    allow,
  }
  const sig = JSON.stringify(body)
  let pending = pendingReq.get()
  if (!pending || pending.sig !== sig) { pending = { sig, id: newRequestId() }; pendingReq.set(pending) }
  busy.value = allow ? 'allow' : 'deny'
  error.value = ''
  try {
    const r = await disclose({ ...body, request_id: pending.id })
    pendingReq.set(null)
    props.card._disclosure_undelivered = allow && r.status === 'allowed' ? { grant_ref: r.grant_ref, expires_at: r.expires_at, deadline_ms: deadlineOf(r) } : { withheld: true }
  } catch (e) {
    if (!e.status || e.status >= 500) {
      error.value = '网络中断，没有确认是否已记录，请重试'
    } else {
      pendingReq.set(null)
      error.value = e.message
    }
  } finally {
    busy.value = ''
  }
}
</script>

<template>
  <div class="disclosure-panel">
    <div class="kv">
      <div class="row"><span class="k">接收方</span><span class="v">{{ card.recipient_label }}</span></div>
      <div v-if="card.purpose_label" class="row"><span class="k">用途</span><span class="v">{{ card.purpose_label }}</span></div>
      <div v-if="card.validity_label" class="row"><span class="k">有效期</span><span class="v">{{ card.validity_label }}</span></div>
    </div>

    <h4 class="sec">{{ kind.pick }}</h4>
    <div v-if="state === 'loading'" class="box" aria-busy="true"><div class="skel" /><div class="skel" /></div>
    <div v-else-if="state === 'error'" class="callout red" role="alert">
      本人档案读取失败。<button type="button" class="link" @click="load">重试</button>
    </div>
    <div v-else-if="!verified.length" class="callout red" role="status">{{ kind.none }}</div>
    <fieldset v-else class="box" :disabled="!!busy || disabled">
      <legend class="sr-only">{{ kind.pick }}</legend>
      <label v-for="i in items" :key="i.ref" class="opt" :class="{ off: !i.verified, on: subject === i.ref }">
        <input v-model="subject" type="radio" :name="uid" :value="i.ref" :disabled="!i.verified">
        <span class="lbl">{{ i.masked_label }}</span>
        <span class="badge" :class="i.verified ? 'green' : 'neutral'">{{ i.verified ? '已核验' : '未核验' }}</span>
      </label>
    </fieldset>

    <template v-if="state !== 'ready' || verified.length">
      <h4 class="sec">将分享的资料</h4>
      <div class="box">
        <div v-for="f in fields" :key="f.key" class="opt field">
          <span :id="`${uid}-${f.key}`" class="lbl">{{ f.label }}</span>
          <span v-if="f.required" class="need">必需</span>
          <button v-else type="button" role="switch" class="sw" :aria-checked="String(!!on[f.key])"
                  :aria-labelledby="`${uid}-${f.key}`" :disabled="!!busy || disabled" @click="toggle(f.key)"><i /></button>
        </div>
      </div>
      <div class="callout plain">只分享给这一家接收方，只用于这一单。付款还要你另外确认。</div>
    </template>

    <div class="btns">
      <template v-if="state === 'ready' && !verified.length">
        <van-button size="small" block :loading="busy === 'deny'" :disabled="disabled" @click="submit(false)">不分享，只浏览候选</van-button>
      </template>
      <template v-else>
        <van-button size="small" :loading="busy === 'deny'" :disabled="!!busy || disabled || state !== 'ready'" @click="submit(false)">不分享</van-button>
        <van-button size="small" type="danger" :loading="busy === 'allow'" :disabled="!!busy || disabled || state !== 'ready' || !canAgree"
                    @click="submit(true)">同意分享</van-button>
      </template>
    </div>
    <p v-if="error" class="err" role="alert">{{ error }}</p>
  </div>
</template>

<style scoped>
.sec { margin: var(--space-3) 0 6px; font-size: var(--fs-sm); line-height: 20px; font-weight: 600; color: var(--muted); }
.box { margin: 0; padding: 0; border: 0; min-width: 0; border-radius: var(--radius-md); background: var(--surface-2); overflow: hidden; }
.opt {
  display: flex; align-items: center; gap: 10px; min-height: 52px; padding: 0 var(--space-3);
  font-size: var(--fs-body); line-height: 21px; color: var(--ink); box-shadow: inset 0 -1px 0 var(--line);
}
.opt:last-child { box-shadow: none; }
label.opt { cursor: pointer; }
.opt.on .lbl { font-weight: 600; }
.opt.off { color: var(--faint); cursor: default; }
.opt input { flex: none; width: 20px; height: 20px; margin: 0; accent-color: var(--brand); }
.lbl { flex: 1; min-width: 0; }
.need { flex: none; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.badge {
  flex: none; display: inline-flex; align-items: center; height: 22px; padding: 0 8px; border-radius: var(--radius-pill);
  font-size: var(--fs-xs); font-weight: 500;
}
.badge.green { background: var(--green-soft); color: var(--green-ink); }
.badge.neutral { background: var(--surface); color: var(--muted); }
/* 开关：40×20，开为 brand */
.sw {
  flex: none; position: relative; width: 40px; height: 20px; padding: 0; border: 0; border-radius: var(--radius-pill);
  background: var(--line); cursor: pointer; transition: background-color 0.2s;
}
.sw i { position: absolute; top: 2px; left: 2px; width: 16px; height: 16px; border-radius: 50%; background: var(--surface); transition: transform 0.2s; box-shadow: 0 1px 2px rgba(20, 30, 50, 0.2); }
.sw[aria-checked="true"] { background: var(--brand); }
.sw[aria-checked="true"] i { transform: translateX(20px); }
.sw:disabled { opacity: 0.5; cursor: default; }
.sw:focus-visible { outline: 2px solid var(--info); outline-offset: 2px; }
.skel { height: 52px; margin: 0 var(--space-3); box-shadow: inset 0 -1px 0 var(--line); background: linear-gradient(var(--surface-2), var(--surface-2)); }
.callout { margin-top: var(--space-3); padding: var(--space-2) var(--space-3); border-radius: var(--radius-sm); font-size: var(--fs-sm); line-height: 20px; }
.callout.plain { background: var(--surface-2); color: var(--muted); }
.callout.red { background: var(--red-soft); color: var(--red-ink); }
.link { padding: 0; border: 0; background: none; font: inherit; color: var(--brand); cursor: pointer; }
.btns .van-button { height: 38px; }
.err { margin: var(--space-2) 0 0; font-size: var(--fs-xs); line-height: 18px; color: var(--red-ink); }
@media (prefers-reduced-motion: reduce) { .sw, .sw i { transition: none; } }
</style>
