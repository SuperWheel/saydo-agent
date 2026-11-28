// 对话代次（REQ-0014 审查 P2-6）：开新对话（重置演示数据、换账号、退出登录）时代次加一，并中止属于旧对话的在途请求。
// 异步回调回来时先看代次：发出时的对话已经不在了，就整体丢弃结果（不写 session_id、不追加消息、不撤回、不回填输入框、
// 不弹提示），旧对话的回复不会写进新对话。纯逻辑，不依赖 Vue 和浏览器，单测见 conversation.test.js

export function createConversation() {
  let gen = 0
  const live = new Set() // 在途、还能中止的操作

  return {
    get gen() { return gen },
    // 记下的代次是不是当前对话（消息上记的 gen、回调开始时记下的 gen 都用这个判断）
    isCurrent: (g) => g === gen,
    // 开始一次属于当前对话的异步操作：signal 交给 fetch，对话重置时被中止；alive() 在对话重置后变为 false。
    // 操作结束（成功、失败都算）时调 end()，之后重置不再中止它
    begin() {
      const g = gen
      const ctrl = new AbortController()
      const op = {
        gen: g,
        signal: ctrl.signal,
        alive: () => g === gen,
        end: () => { live.delete(op) },
        abort: (reason) => ctrl.abort(reason),
      }
      live.add(op)
      return op
    },
    // 开新对话：代次加一，中止所有在途操作（被中止的请求抛 AbortError，api.js 不对它做任何鉴权处理）
    reset() {
      gen += 1
      const ops = [...live]
      live.clear()
      for (const op of ops) op.abort(new Error('conversation reset'))
      return gen
    },
    get pending() { return live.size },
  }
}
