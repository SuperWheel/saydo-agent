// 接口返回 401 时要不要做鉴权丢失处理（回登录页 / 回人脸页），纯函数，单测见 auth.test.js。
// 请求在途期间凭证可能已被替换：用户重新登录（auth 代次变了）或重新过了人脸（进入凭证变了）。
// 这种旧凭证换来的 401 说的是旧凭证，不能拿来清掉现在的凭证、把刚验证完的用户踢回去，判为 stale，只当普通失败
//   sent / now：{ epoch, entry }，发请求时和收到响应时的登录代次与进入凭证
// 返回 'login' | 'entry' | 'stale' | null
export function authLoss({ status, loginRequired, entryRequired, sent, now }) {
  if (status !== 401 || (!loginRequired && !entryRequired)) return null
  if (sent.epoch !== now.epoch) return 'stale' // 之后登录过、退出过或换了账号：会话 cookie 已不是发请求时那个
  if (loginRequired) return 'login'
  if (now.entry && sent.entry !== now.entry) return 'stale' // 之后重新过了人脸、换了新凭证；凭证已清空或过期时仍按真实失效处理
  return 'entry'
}

// 请求被中止（超时、对话作废）时抛的错误：调用方按失败处理，不做任何鉴权丢失处理
export function abortError(signal) {
  const err = new Error('请求已中止')
  err.name = 'AbortError'
  err.aborted = true
  if (signal?.reason !== undefined) err.cause = signal.reason
  return err
}

// 读响应体（JSON）。401 的响应头可能已经到了、响应体还没到时请求被中止，这时 res.json() 会抛错：
//   被中止（signal 已中止或错误本身是 AbortError）→ 抛 abortError，调用方不能再看响应头去回登录页 / 人脸页
//   响应体不是 JSON（空响应体、网关错误页）→ 当空对象，状态码和鉴权头照常处理
export async function readBody(res, signal) {
  if (signal?.aborted) throw abortError(signal)
  try {
    return await res.json()
  } catch (e) {
    if (signal?.aborted || e?.name === 'AbortError') throw abortError(signal)
    return {}
  }
}

// 这次成功的请求是不是换了会话凭证（要推进登录代次）。authChange 为函数时按响应体判断：
// 比如打开一次性链接，只有办理链接（purpose 为 handoff）后端才写会话 cookie，结果链接不写
export function changedAuth({ ok, authChange, data }) {
  if (!ok || !authChange) return false
  return typeof authChange === 'function' ? !!authChange(data) : true
}
