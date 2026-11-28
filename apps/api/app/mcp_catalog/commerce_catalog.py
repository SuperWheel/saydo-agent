"""外卖与商城共用的只读目录描述及报价交接。所有金额均为整数分。"""
from datetime import datetime, timedelta, timezone
from math import ceil

from .spec import Tool, field


ZONE = timezone(timedelta(hours=8))
NOON = "2026-11-28T12:00:00+08:00"
LIMIT = "2026-11-28T12:30:00+08:00"
COMMERCE = "app/scenes/commerce.py:"
BANK = "app/scenes/banking.py:"
API = "app/scenes/api.py:"
SHOPS = "app/core_mock/shops.py:"


def dt(value):
    try:
        parsed = datetime.fromisoformat(value)
        if parsed.tzinfo is not None:
            return parsed.astimezone(ZONE)
    except (ValueError, OverflowError):
        pass
    raise ValueError("请输入带时区的 ISO 8601 日期时间")


def iso(value):
    return value.isoformat(timespec="seconds")


def minutes(later, earlier):
    return int((dt(later) - dt(earlier)).total_seconds() // 60)


def shift(value, n):
    return iso(dt(value) + timedelta(minutes=n))


class Catalog:
    """字段注册表复用同一字段在相邻工具中的名称、约束与样例。"""

    def __init__(self, domain):
        self.domain = domain
        self.tools = []
        self.fields = {}
        self.examples = {}
        self.label = "餐单" if domain == "food" else "商城订单"
        self.access = f"演示账号已关联{self.label}所属服务。仅在本地计算；精确地址按单独用途授权。付款和退款由银行 App 确认及核身。"

    def arg(self, key, typ, desc, example, **spec):
        self.fields[key] = (typ, desc, spec)
        self.examples[key] = example

    def stage(self, source, handoff, fallback):
        self.source, self.next_step, self.fallback = source, handoff, fallback

    def tool(self, name, title, purpose, utterance, args, outs, run, *, handoff=None, source=None, fallback=None):
        ins = {}
        example = {}
        for token in args.split():
            key = token.rstrip("?")
            typ, desc, extra = self.fields[key]
            ins[key] = field(typ, desc, **extra, optional=token.endswith("?"))
            example[key] = self.examples[key]
        outputs = {}
        for part in outs.split("|"):
            key, typ, desc = part.split(":", 2)
            outputs[key] = field(typ, desc)

        def invoke(params):
            result = run(**params)
            values = (result,) if len(outputs) == 1 else result
            if len(values) != len(outputs):
                raise ValueError("模拟输出字段不完整")
            return dict(zip(outputs, values))

        self.tools.append(Tool(
            name=f"{self.domain}.{name}", title=title, purpose=purpose,
            trigger=f"处理{self.label}时，用户需要{title}。", utterance=utterance,
            inputs=ins, outputs=outputs, example=example, run=invoke,
            sources=[source or self.source], handoff=handoff or self.next_step,
            permission=self.access, fallback=fallback or self.fallback,
        ))


def common(c, ref_key, variant_key, price, variants, fee):
    """同一笔餐单或商城订单从费用和库存核算到银行提议、原单对账的交接。"""
    item = c.examples[ref_key]
    variant = c.examples[variant_key]
    domain, label = c.domain, c.label
    quote_source = COMMERCE + ("food_quote" if domain == "food" else "shop_quote")
    buy = f"{domain}.buy"
    after = "food.cancel" if domain == "food" else "shop.return"
    ttl = 5 if domain == "food" else 120
    unit = price(item)
    total = unit + fee(item)
    for key, desc, ex in (
        ("total_fen", "所选单的含费总额（分）", total), ("available_fen", "指定来源可用金额（分，已减预占）", total + 1600),
        ("paid_fen", "原单银行已扣本金（分）", total), ("refunded_fen", "原单已实际到账退款（分）", 0),
        ("reserved_fen", "该原单其他待处理退款预占（分）", 0), ("prior_fen", "前次确认卡的含费总额（分）", total),
        ("current_fen", "重新核得的含费总额（分）", total + 100), ("paid_limit_fen", "人为给定的本次可支付上限（分）", total + 2000),
    ):
        c.arg(key, "integer", desc, ex, minimum=0)
    for key, desc, ex in (
        ("old_version", "此前保存的版本（正整数）", 1), ("current_version", "从原场景重新读取的当前版本", 2),
        ("quote_version", "原场景签发的报价版本；使用实际报价替换样例", 1),
        ("event_version", "机构传来的事件版本（接单为 1）", 2),
        ("last_version", "当前原单最后已应用的机构事件版本", 1),
        ("people", "一起承担本单费用的人数", 3),
    ):
        c.arg(key, "integer", desc, ex, minimum=1, maximum=1000000)
    for key, desc, ex in (
        ("quote_ref", "原场景签发的报价引用；演示值仅供组装", "Q-demo-"+domain),
        ("order_id", "本人的银行场景原订单号", "O-demo-"+domain),
        ("provider_order_ref", "机构原单号，形式为 服务:银行订单号", domain+":O-demo-"+domain),
        ("address_ref", "演示收货档案引用，不接收地址正文", "address-1"),
        ("session_id", "本人的银行 App 会话引用", "session-demo"),
        ("request_id", "同一次意图重试时复用的请求标识", "request-demo-"+domain),
        ("source_ref", "付款来源引用，默认 debit 或用户选择的 pot:<id>", "debit"),
        ("old_source_ref", "旧确认卡显示的资金来源", "debit"),
        ("grant_ref", "银行按接收方、用途及商品签发的许可引用", "G-demo-"+domain),
        ("recipient", "授权记录上的接收模块", domain), ("context_ref", "授权记录上绑定的餐品或 SKU", item),
        ("grant_purpose", "授权记录的用途", "delivery"), ("subject_ref", "许可绑定的地址档案", "address-1"),
        ("quoted_at", "原场景报价时间，带时区", NOON), ("as_of", "演示观察时刻，带时区", NOON),
        ("valid_until", "原场景报价失效时刻，带时区", shift(NOON, ttl)),
        ("provider_state", "原场景机构履约阶段", "accepted"),
        ("bank_state", "银行原单状态 paid/refund_pending/refunded/unpaid", "paid"),
        ("reason", "用户描述的售后原因", "选错了规格"), ("receipt_ref", "银行侧回执编号，仅供核对", "R-demo"),
        ("event_id", "收到的机构事件唯一标识", "event-demo-2"),
    ):
        c.arg(key, "string", desc, ex, minLength=1, maxLength=200)
    c.arg("seen_ids", "array", "本单已经应用的机构事件标识", ["event-demo-1"], items={"type":"string"})
    c.arg("connected", "boolean", "当前演示账号该模块是否关联", True)
    c.arg("allow", "boolean", "用户针对指定地址接收方和用途的决定", False)
    c.arg("budget_fen", "integer", "用户给出的单笔预算上限（分）", 4000 if domain == "food" else 35000, minimum=0)
    c.arg("quantity", "integer", "所选同规格件数或份数（1 至 99）", 1, minimum=1, maximum=99)

    t = c.tool
    c.stage(quote_source, f"将含费总额传给 {domain}.funding_gap 的 total_fen；预算结余供用户重选，选定{ref_key}及数量后到原场景重新报价。",
            "金额统一用非负整数分。超出预算时减少数量或重选，实际支付额以重新签发的原场景报价为准。")
    def breakdown(**x):
        unit_fen = price(x[ref_key])
        fees = fee(x[ref_key])
        base = unit_fen * x["quantity"]
        return base, fees, base + fees
    fee_key = "delivery_fen" if domain == "food" else "shipping_fen"
    t("price_breakdown",label+"价款拆分","按目录单价和购买量分开计算商品款与一单配送费。","这单的商品和配送分别要多少？",
      f"{ref_key} quantity", f"base_fen:integer:商品小计（分）|{fee_key}:integer:本单配送费用（分）|total_fen:integer:含费总价（分）", breakdown)
    t("budget_headroom",label+"预算结余","从预算扣除商品小计和一次配送费，负数表示超支。","选这款以后我的预算还剩多少？",
      f"{ref_key} quantity budget_fen", "remaining_fen:integer:预算减含费价（分，可负）",lambda **x:x["budget_fen"]-breakdown(**x)[2])
    t("affordable_quantity","预算可买数量","扣除单次配送费后整除单价，给出预算允许的数量上限（未计库存）。","把配送费留出来，最多买几份？",
      f"{ref_key} budget_fen", "max_quantity:integer:单笔预算允许数量，至多99",lambda **x:min(99,max(0,(x["budget_fen"]-fee(x[ref_key]))//price(x[ref_key]))))
    def shares(total_fen,people):
        base,remainder = divmod(total_fen,people)
        return base,remainder,base+(remainder>0)
    t("split_cost",label+"均摊试算","将整单含费金额按人数均分，按分处理尾差。","三个人平摊这单，每人算多少钱？",
      "total_fen people","base_share_fen:integer:每人基本份额（分）|extra_people:integer:需多承担一分的人数|largest_share_fen:integer:个人最高份额（分）",shares,
      handoff="将 base_share_fen 和 extra_people 给用户核算分摊；实际订单仍按 total_fen 单笔办理。")
    t("changed_price",label+"重报差额","比较旧确认卡金额与重报金额，提示重新选择。","重新核价以后涨了多少？",
      "prior_fen current_fen","delta_fen:integer:新价减旧价（分）|changed:boolean:金额是否变化",
      lambda prior_fen,current_fen:(current_fen-prior_fen,current_fen!=prior_fen))
    t("effective_unit_cost","含费平均单价","把配送费分配到每份或每件上，以向上取整的分值给预算估算。","算上运费，每件平均最多多少钱？",
      f"{ref_key} quantity","unit_ceiling_fen:integer:均摊后向上取整的单位成本（分）",lambda **x:ceil(breakdown(**x)[2]/x["quantity"]))

    c.stage(COMMERCE+"_read_stock",f"将{ref_key}、{variant_key}、quantity 交原场景 /api/scene/{domain}/quotes 重查库存。",
            "商品或规格不存在时返回错误；库存不足时重新选规格或数量，不建立预占。")
    def stock(x):
        sizes=variants(x[ref_key])
        key=x[variant_key]
        if key not in sizes:
            raise ValueError("规格不存在，请重新列出可选规格")
        return sizes[key]
    t("variant_inventory","规格库存快照","查看选定规格的夹具初始库存以及能否选择。","这个规格还有几件？",
      f"{ref_key} {variant_key}","available_units:integer:演示夹具库存数量|selectable:boolean:库存大于零",lambda **x:(stock(x),stock(x)>0))
    t("quantity_shortfall","所选数量缺口","核对同一规格的库存与所需数量，返回缺口、可满足份数。","要的数量凑得齐吗，差几件？",
      f"{ref_key} {variant_key} quantity","missing_units:integer:不足数量|fulfillable_units:integer:当前能供应数量",
      lambda **x:(max(0,x["quantity"]-stock(x)),min(x["quantity"],stock(x))))
    t("stock_after_selection","选择后库存试算","在满足整单数量时测算剩余量；库存不足时保持快照原值。","如果选这几件，店里还剩多少？",
      f"{ref_key} {variant_key} quantity","remaining_units:integer:试算剩余量|can_fulfill:boolean:是否能完整供货",
      lambda **x:(stock(x)-x["quantity"] if stock(x)>=x["quantity"] else stock(x),stock(x)>=x["quantity"]))
    t("inventory_key","生成规格库存键","按模块、目录引用、规格组装场景库存键用于核对。","这次核价对应哪条库存记录？",
      f"{ref_key} {variant_key}","inventory_key:string:模块:商品:规格的复合键",
      lambda **x:f"{domain}:{x[ref_key]}:{x[variant_key]}" if stock(x)>=0 else "", source=COMMERCE+"_stock_key")

    c.stage(API+"disclose",f"向原场景 POST /api/scene/disclosures 提交 scope 及用户选择；用返回的 grant_ref 和 {ref_key} 到本次报价。",
            "拒绝、过期或接收方不一致时返回公开候选；需要办理时由用户重新选择本次地址许可。")
    t("disclosure_scope","准备配送资料授权范围","为指定商品及收货档案草拟最少字段的授权范围。","这家店要用我的哪些资料？",
      f"{ref_key} address_ref","scope:object:recipient 模块、purpose=delivery、fields=[address]、subject_ref 地址引用、context_ref 商品",
      lambda **x:{"recipient":domain,"purpose":"delivery","fields":["address"],"subject_ref":x["address_ref"],"context_ref":x[ref_key]})
    t("grant_scope_match","核对许可适用对象","对照本次模块、配送用途、商品和档案引用，报告所有不匹配项；有效期由原场景复查。","之前的地址许可这单也能用吗？",
      f"{ref_key} address_ref recipient context_ref grant_purpose subject_ref","mismatches:array:不匹配的授权字段名",
      lambda **x:[k for k,v in {"recipient":domain,"context_ref":x[ref_key],"grant_purpose":"delivery","subject_ref":x["address_ref"]}.items() if x[k]!=v])
    t("disclosure_choice","解释地址授权选择","按用户允许或拒绝的决定列出可继续的操作。","我不想给地址，现在还能做什么？",
      "allow","allowed_steps:array:此选择允许继续的步骤",lambda allow:["browse","request_scoped_grant"] if allow else ["browse"])

    c.stage(quote_source,f"在原场景重查报价；将真实 quote_ref、quote_version 交 {domain}.funding_query，过期或变更时重新选单。",
            "在截止时刻或之后视为过期；版本变化或解除关联时不用旧报价，提示重新核价。")
    t("quote_expiry","推算报价截止","按本场景的报价有效时长计算截止时刻。","这次核价最晚能用到几点？",
      "quoted_at","valid_until:string:报价失效时刻（东八区 ISO 8601）",lambda quoted_at:shift(quoted_at,ttl))
    t("quote_time_left","检查报价剩余时间","计算剩余整秒并标记是否仍在报价窗口。","这张报价现在还来得及用吗？",
      "valid_until as_of","seconds_left:integer:距过期剩余整秒（过期时为零）|expired:boolean:是否到达截止",
      lambda valid_until,as_of:(max(0,int((dt(valid_until)-dt(as_of)).total_seconds())),dt(as_of)>=dt(valid_until)))
    t("connection_resume","关联恢复后的办理分流","根据关联状态和两次模块版本决定继续浏览、重新授权报价或恢复关联。","我刚重开关联，旧单还可以接着付吗？",
      "connected old_version current_version","next_step:string:connect、refresh_grant_and_quote 或 check_quote",
      lambda connected,old_version,current_version:"connect" if not connected else ("refresh_grant_and_quote" if old_version!=current_version else "check_quote"),
      source=API+"set_connection")
    t("quote_recheck","确认前价格版本核对","同时比对价格、版本和时效，列出需要重新核价的原因。","再帮我核一下这个价有没有变。",
      "old_version current_version prior_fen current_fen valid_until as_of","issues:array:VERSION_CHANGED、PRICE_CHANGED、EXPIRED 的零或多项",
      lambda **x:[tag for tag,changed in (("VERSION_CHANGED",x["old_version"]!=x["current_version"]),("PRICE_CHANGED",x["prior_fen"]!=x["current_fen"]),("EXPIRED",dt(x["as_of"])>=dt(x["valid_until"]))) if changed],
      source=COMMERCE+"resolve")

    c.stage(BANK+"propose",f"仅携带草稿字段进入银行 App 的 /api/scene/proposals；只使用原场景签发并重新校验的 ref 和版本，等待用户逐笔确认核身。",
            "缺少有效会话、来源、报价或版本时停止办理；修改选择后重新出确认卡。")
    t("funding_query","准备资金来源查询","把真实报价引用映射成查询资金来源所需的参数。","这单我可以选哪些付款账户？",
      "quote_ref","query:object:operation 与 ref，可交 GET /api/scene/funding-sources",
      lambda quote_ref:{"operation":buy,"ref":quote_ref},source=BANK+"funding",handoff="将 query.operation、query.ref 交 GET /api/scene/funding-sources，以该接口返回的本人来源为准。")
    t("funding_gap","测算支付来源缺口","以用户选定来源的可用额核对含费总额。","我的这个罐够付这单吗？",
      "total_fen available_fen","shortfall_fen:integer:缺口（分）|enough:boolean:可用额是否覆盖总额",
      lambda total_fen,available_fen:(max(0,total_fen-available_fen),available_fen>=total_fen),source=BANK+"_sources")
    t("source_switch","判断换来源是否重提","比较本次资金来源与旧确认卡来源，决定是否需要重建提议。","改成从心愿罐出钱，要重新确认吗？",
      "old_source_ref source_ref","repropose:boolean:是否因换来源重提",lambda old_source_ref,source_ref:old_source_ref!=source_ref)
    t("purchase_proposal","组装购买提议草稿","绑定原报价、版本、会话、请求号及用户选定来源，只生成请求字段。","把这单整理好，我去银行确认。",
      "quote_ref quote_version session_id request_id source_ref","proposal:object:operation、ref、ref_version、session_id、request_id、source_ref",
      lambda quote_ref,quote_version,session_id,request_id,source_ref:dict(operation=buy,ref=quote_ref,ref_version=quote_version,session_id=session_id,request_id=request_id,source_ref=source_ref))
    t("refund_proposal","组装原路退款提议草稿","将原场景售后报价映射到退款提议，由银行根据原单解析退款来源。","帮我整理退款申请，要退回原账户。",
      "quote_ref quote_version session_id request_id","proposal:object:售后 operation、ref、ref_version、session_id、request_id，无自选来源",
      lambda quote_ref,quote_version,session_id,request_id:dict(operation=after,ref=quote_ref,ref_version=quote_version,session_id=session_id,request_id=request_id))

    c.stage(COMMERCE+"reconcile_provider_event",f"将 order_id 交 GET /api/scene/orders/{{order_id}} 读取本人原单；用 provider_order_ref 匹配商家状态。",
            "回执、订单或事件引用不匹配时保留银行记录，按原单刷新；禁止再次创建扣款。")
    t("provider_reference","拼接机构订单引用","由原银行订单号还原商家通知使用的机构引用。","银行和商家订单怎么对上？",
      "order_id","provider_order_ref:string:含服务前缀的原机构订单号",lambda order_id:f"{domain}:{order_id}")
    t("receipt_link","检查机构回执归单","检验收到的机构引用是否属于当前服务和指定银行订单。","收到的商家通知真的是这笔订单吗？",
      "provider_order_ref order_id","matches:boolean:机构引用是否严格对应此单",
      lambda provider_order_ref,order_id:provider_order_ref==f"{domain}:{order_id}")
    t("event_dedup","判定机构回调是否应忽略","同时校验事件号和版本，区分重复、过时与较新的机构通知。","同一条商家通知又来了，还要处理吗？",
      "event_id seen_ids event_version last_version","decision:string:duplicate、stale 或 inspect_new",
      lambda event_id,seen_ids,event_version,last_version:"duplicate" if event_id in seen_ids else ("stale" if event_version<=last_version else "inspect_new"))
    t("disconnected_order","服务断连时的查单范围","确定当前是否能刷新商家进度，仍将原银行订单号交回查单入口。","服务断开了，我还能查到付款回执吗？",
      "order_id connected","order_id:string:银行原单引用|provider_refresh:boolean:是否可以刷新机构状态",
      lambda order_id,connected:(order_id,connected),source=BANK+"reconcile")
    t("settlement_view","对照银行与机构两种状态","保留银行状态、商户状态以及回执编号，供双栏展示。","我付款了吗，商家又到哪一步了？",
      "bank_state provider_state receipt_ref","bank:object:银行 state 与 receipt_ref|merchant:object:机构 state",
      lambda bank_state,provider_state,receipt_ref:({"state":bank_state,"receipt_ref":receipt_ref},{"state":provider_state}),source=BANK+"public_order")

    c.stage(COMMERCE+"_aftersale_facts","将 order_id 和申请原因交 POST /api/scene/orders/{order_id}/cancel-quote；仅用签发的售后报价去银行提议。",
            "已退、正在退款或无可退额时查询原记录；能否办理按当前机构状态和原单实际条款复核。")
    t("refund_capacity","计算原单可退余额","从原单已付额依次扣除已入账退款及其他在途预占。","算上正在处理的退款，这单还能退多少？",
      "paid_fen refunded_fen reserved_fen","remaining_fen:integer:可继续申请上限（分）",
      lambda paid_fen,refunded_fen,reserved_fen:max(0,paid_fen-refunded_fen-reserved_fen),source=BANK+"refund_allocations")
    t("refund_destination","核对退款去向","从原单资金来源生成原路退回的说明。","退款最后会回到哪里？",
      "order_id source_ref","parent_order_id:string:原银行订单引用|original_source:string:原付款来源引用",
      lambda order_id,source_ref:(order_id,source_ref))
    t("aftersale_request","准备原单售后询价","构造引用原订单的售后查价路径及原因，等待机构计算可退额。","先帮我看看选错规格能不能退。",
      "order_id reason","order_id:string:需查询的银行原单|body:object:售后报价请求体 reason",
      lambda order_id,reason:(order_id,{"reason":reason}),source=COMMERCE+"cancel_quote")
