// 报价和资料许可的到期时间。后端按演示时钟算 expires_at，和浏览器日期可能不同，
// 所以优先用后端给的剩余秒数 expires_in_s 换算成本机截止时刻；没有时才退回 expires_at。

/** 本机截止时刻（毫秒）；两样都没有时返回 Infinity（视为不过期）。 */
export function deadlineOf(o) {
  if (!o) return Infinity
  if (Number.isFinite(o.expires_in_s)) return Date.now() + o.expires_in_s * 1000
  const t = o.expires_at ? Date.parse(o.expires_at) : NaN
  return Number.isFinite(t) ? t : Infinity
}

/** 收到报价时调用一次，记下本机截止时刻 deadline_ms。 */
export function stamp(o) {
  return o ? { ...o, deadline_ms: deadlineOf(o) } : o
}

/** 剩余毫秒；未 stamp 过的对象按 deadlineOf 现算。 */
export function leftMs(o, now = Date.now()) {
  if (!o) return 0
  return (o.deadline_ms ?? deadlineOf(o)) - now
}
