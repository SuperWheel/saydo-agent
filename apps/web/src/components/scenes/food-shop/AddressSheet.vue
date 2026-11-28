<script setup>
// 分享送餐／收货地址弹层（设计规范 §6.4）：入参用 5 号包 disclosure 卡的字段，结束时发 done：{grant_ref} 或 {withheld:true}。
// 合并 5 号包后弹层主体换成 <DisclosurePanel :card @done>，外形（底部弹层）不变。
// done 里额外带 subject_ref（用户选的地址引用，D03／D05 用它做 address_ref）、expires_at（许可到期时间）和 recipient。
import { ref, watch } from 'vue'
import { showToast } from 'vant'
import { disclose, newRequestId, profileRefs } from './_pending5/scene'

const props = defineProps({
  card: { type: Object, required: true }, // {recipient, recipient_label, purpose, purpose_label, kind, fields, context_ref, validity_label}
  show: { type: Boolean, default: false },
  title: { type: String, default: '分享送餐地址' },
  goodsLabel: { type: String, default: '这份餐' },
})
const emit = defineEmits(['update:show', 'done'])

const loading = ref(false)
const loadError = ref('')
const items = ref([])
const picked = ref('')
const busy = ref('')
// generation：每次打开、关闭都加一；请求返回时代数变了（弹层已关或被新一次打开取代）就丢弃结果
let gen = 0
// H14 的 request_id 只在载荷完全相同时复用（同一地址重试）；换地址、改成拒绝都新生成
let lastKey = ''
let requestId = ''

async function load() {
  const g = gen
  loading.value = true
  loadError.value = ''
  try {
    const r = await profileRefs(props.card.kind || 'address')
    if (g !== gen) return
    items.value = r.items || []
    picked.value = items.value.find((i) => i.verified)?.ref || items.value[0]?.ref || ''
  } catch (e) {
    if (g === gen) loadError.value = e.message
  } finally {
    if (g === gen) loading.value = false
  }
}

watch(() => props.show, (v) => {
  gen += 1
  busy.value = ''
  if (!v) return
  lastKey = ''
  load()
}, { immediate: true })

// 提交时对接收方、上下文和地址做快照，请求体和 done 都用快照
function snapshot(allow) {
  const b = {
    recipient: props.card.recipient, purpose: props.card.purpose, fields: (props.card.fields || []).map((f) => f.key),
    context_ref: props.card.context_ref, allow,
  }
  if (allow) b.subject_ref = picked.value // 拒绝时不带任何地址引用
  const key = JSON.stringify(b)
  if (key !== lastKey) { lastKey = key; requestId = newRequestId() }
  return { ...b, request_id: requestId }
}

async function allow() {
  if (busy.value || !picked.value) return
  const g = gen
  const body = snapshot(true)
  busy.value = 'allow'
  try {
    const r = await disclose(body)
    if (g !== gen) return
    emit('update:show', false)
    emit('done', { grant_ref: r.grant_ref, expires_at: r.expires_at, expires_in_s: r.expires_in_s, subject_ref: body.subject_ref, recipient: body.recipient })
  } catch (e) {
    if (g === gen) showToast(e.message)
  } finally {
    if (g === gen) busy.value = ''
  }
}

// 拒绝：记一笔 withheld，资料不传；记录失败也按拒绝处理，不会因此下单
async function deny() {
  if (busy.value) return
  const g = gen
  const body = snapshot(false)
  busy.value = 'deny'
  try { await disclose(body) } catch { /* 拒绝不依赖记录成功 */ }
  if (g !== gen) return
  busy.value = ''
  emit('update:show', false)
  emit('done', { withheld: true, recipient: body.recipient })
}

// 请求进行中不能关弹层
function onShow(v) { if (!busy.value) emit('update:show', v) }
</script>

<template>
  <van-popup :show="show" position="bottom" round :closeable="!busy" :close-on-click-overlay="!busy" class="sheet-pop"
             teleport="body" :style="{ maxHeight: '80%' }" @update:show="onShow">
    <div class="sheet-frame" data-testid="address-sheet" role="dialog" :aria-label="title">
      <div class="sheet-head"><div class="sheet-title center">{{ title }}</div></div>
      <div class="sheet-body">
        <p class="lead">言行会把你选的地址分享给 {{ card.recipient_label }}，{{ card.purpose_label }}。不分享也可以继续查看候选，但{{ goodsLabel }}不能下单。</p>
        <div class="sec">送到哪里</div>
        <div v-if="loading" class="state"><van-loading size="16" />正在读取已核验的地址</div>
        <div v-else-if="loadError" class="state">{{ loadError }}<van-button size="small" class="b38" @click="load">重试</van-button></div>
        <div v-else-if="!items.length" class="state">没有已核验的地址，这一单不能下单。</div>
        <div v-else role="radiogroup" aria-label="送到哪里">
          <button v-for="a in items" :key="a.ref" type="button" class="opt" role="radio" :aria-checked="picked === a.ref"
                  :disabled="!!busy" data-testid="address-option" @click="picked = a.ref">
            <span class="radio" :class="{ on: picked === a.ref }" />
            <span><span>{{ a.masked_label }}</span><span class="sub">{{ a.verified ? '已核验' : '未核验' }}</span></span>
          </button>
        </div>
        <div class="sec">分享的内容</div>
        <div class="row"><span class="k">接收方</span><span class="v">{{ card.recipient_label }}</span></div>
        <div v-for="f in card.fields" :key="f.key" class="row"><span class="k">{{ f.label }}</span><span class="v">{{ f.hint }}</span></div>
        <div class="row"><span class="k">用途</span><span class="v">{{ card.validity_label || card.purpose_label }}</span></div>
        <div class="btns right">
          <van-button size="small" class="b38 w-deny" :loading="busy === 'deny'" :disabled="!!busy" @click="deny">不分享</van-button>
          <van-button size="small" type="danger" class="b38 w-allow" :loading="busy === 'allow'" :disabled="!!busy || !picked"
                      @click="allow">允许分享并核价</van-button>
        </div>
      </div>
    </div>
  </van-popup>
</template>

<style scoped src="./scene.css"></style>
<style scoped>
.center { text-align: center; padding-left: 32px; }
.lead { margin: var(--space-2) 0 0; font-size: var(--fs-body); line-height: 21px; }
.sec { margin-top: 14px; }
.opt:disabled { cursor: default; }
.opt { display: flex; align-items: center; gap: 10px; width: 100%; padding: var(--space-3) 0; border: 0;
  border-bottom: 1px solid var(--line-soft); background: none; font: inherit; font-size: var(--fs-body); line-height: 21px;
  color: var(--ink); text-align: left; cursor: pointer; }
.radio { width: 18px; height: 18px; border-radius: 50%; border: 1px solid var(--line); flex: none; display: grid; place-items: center; }
.radio.on { border-color: var(--brand); background: var(--brand); }
.radio.on::after { content: ""; width: 6px; height: 6px; border-radius: 50%; background: var(--on-brand); }
.sub { display: block; font-size: var(--fs-xs); line-height: 18px; color: var(--muted); }
.btns.right { justify-content: flex-end; }
.btns.right .van-button { flex: none; }
.w-deny { width: 104px; }
.w-allow { width: 168px; }
</style>
