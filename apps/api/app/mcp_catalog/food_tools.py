"""午间厨房等三个门店的离线餐单。独立快照与 commerce.MEALS 对齐。"""
from dataclasses import dataclass
from datetime import timedelta

from .commerce_catalog import API, COMMERCE, LIMIT, NOON, Catalog, common, dt, iso, minutes, shift


@dataclass(frozen=True)
class Meal:
    store: str
    label: str
    name: str
    food: int
    fee: int
    eta: tuple
    specs: tuple
    tags: tuple


MEALS = {
    "F11": Meal("FO01","午间厨房","鸡肉饭",3200,400,(20,26),("standard","less_rice"),("鸡肉","chicken")),
    "F12": Meal("FO02","四季轻食","蔬菜饭",2800,400,(23,29),("standard",),("清淡","蔬菜","素","vegetarian")),
    "F13": Meal("FO03","小巷面馆","面套餐",2700,500,(28,35),("standard",),("面","noodle")),
}
TERMS = "开始制作前可取消，退款退回原付款来源。"
C = Catalog("food")


def meal(item_ref):
    if item_ref not in MEALS:
        raise ValueError("餐品已下架或不存在，请从菜单中重新选择")
    return MEALS[item_ref]


def specs(item_ref):
    return {s:10 for s in meal(item_ref).specs}


def price(item_ref):
    return meal(item_ref).food


def delivery(item_ref):
    return meal(item_ref).fee


def amount(item_ref, quantity=1):
    return price(item_ref)*quantity+delivery(item_ref)


def mapped(fn):
    return [fn(i,m) for i,m in MEALS.items()]


def matches(m, text):
    return any(tag in text.lower() for tag in m.tags)


def batch(as_of, deliver_before):
    at = dt(as_of)
    floor = at.replace(minute=at.minute//5*5,second=0,microsecond=0)
    noon = dt(deliver_before).replace(hour=12,minute=0,second=0,microsecond=0)
    return max(floor,noon)


def window(item_ref, as_of, deliver_before, quantity=1):
    start = batch(as_of,deliver_before)
    return dict(zip(("start_at","end_at"),[iso(start+timedelta(minutes=v+2*(quantity-1))) for v in meal(item_ref).eta]))


def listing(area_ref,budget_fen,deliver_before,preferences="",as_of=None):
    at = as_of or iso(dt(deliver_before).replace(hour=12,minute=0,second=0,microsecond=0))
    ok,no=[],[]
    for key,m in MEALS.items():
        w = window(key,at,deliver_before)
        row = dict(item_ref=key,store_ref=m.store,store_name=m.label,name=m.name,specs=list(m.specs),
                   food_fen=m.food,delivery_fen=m.fee,total_fen=amount(key),eta_window=w)
        reasons = []
        if amount(key)>budget_fen:
            reasons.append("OVER_BUDGET")
        if dt(w["end_at"])>dt(deliver_before):
            reasons.append("DELIVERY_TOO_LATE")
        if reasons:
            no.append({**row,"reasons":reasons})
        else:
            ok.append(row)
    cheapest=min((r["total_fen"] for r in ok),default=None)
    earliest=min((r["eta_window"]["end_at"] for r in ok),default=None)
    for r in ok:
        r["reason"]=("符合口味偏好" if matches(meal(r["item_ref"]),preferences) else
                     "较早送达" if r["eta_window"]["end_at"]==earliest else
                     "含配送费价格较低" if r["total_fen"]==cheapest else "在预算内且可按时送达")
    ok.sort(key=lambda r:r["reason"]!="符合口味偏好")
    return ok,no,area_ref,budget_fen,iso(dt(deliver_before))


def timeline(item_ref,quantity,as_of,deliver_before):
    w = window(item_ref,as_of,deliver_before,quantity)
    at,start,end = dt(as_of),dt(w["start_at"]),dt(w["end_at"])
    prep=max(at+timedelta(minutes=3), start-timedelta(minutes=12))
    rider=max(prep,start-timedelta(minutes=5))
    return [{"state":s,"at":iso(d)} for s,d in (("accepted",at),("preparing",prep),("delivering",rider),("delivered",end))]


def body(item_ref,spec,quantity,address_ref,grant_ref,deliver_before,budget_fen):
    if spec not in specs(item_ref):
        raise ValueError("本餐品没有这个规格")
    if quantity>specs(item_ref)[spec] or amount(item_ref,quantity)>budget_fen:
        raise ValueError("数量或预算不足，请重新选择")
    return dict(item_ref=item_ref,spec=spec,quantity=quantity,address_ref=address_ref,grant_ref=grant_ref,
                deliver_before=iso(dt(deliver_before)),budget_fen=budget_fen)


C.arg("item_ref","string","菜单中的餐品引用，例如 F11","F11",minLength=1)
C.arg("spec","string","本餐品规格，例如 standard、less_rice","standard",minLength=1)
common(C,"item_ref","spec",price,specs,delivery)
for key,desc,ex in (
    ("area_ref","公开配送片区引用，用于查菜单，不传精确地址","area-office"),
    ("deliver_before","最迟送达时刻，接受日历交接的带时区 ISO 8601",LIMIT),
    ("preferences","用户口味文字；按夹具标注匹配","清淡"),("store_ref","菜单上的门店编号","FO01"),
    ("keyword","查询文字，可匹配餐品、门店、标签","饭"),("other_item","另一候选餐品编号","F12"),
    ("meeting_at","日历或手工给定的会议开始时刻",shift(NOON,40)),
    ("observed_at","查询模拟履约进度的时间",shift(NOON,16)),
    ("new_spec","用户准备切换到的新规格","less_rice"),("old_deadline","之前使用的最迟送达时间",LIMIT),
):
    C.arg(key,"string",desc,ex,minLength=1,maxLength=200)
for key,desc,ex,low,high in (
    ("meal_minutes","预留用餐分钟数",10,0,180),("target_quantity","改选后的总份数",2,1,99),
    ("buffer_minutes","希望保留的时间余量（分钟）",3,0,180),("max_fee_fen","单次配送费上限（分）",400,0,100000),
    ("fee_limit_percent","可接受的配送费占比上限（整数百分比）",13,0,100),
    ("count","候选卡展示条数",2,1,20),("desired_left","希望门店留给其他订单的份数",2,0,99),
):
    C.arg(key,"integer",desc,ex,minimum=low,maximum=high)
C.arg("item_refs","array","需要比较或分组的餐品编号列表",["F11","F12","F13"],minItems=1,maxItems=99,items={"type":"string"})
C.arg("required_specs","array","本组都希望门店提供的规格",["standard","less_rice"],minItems=1,maxItems=10,items={"type":"string"})
C.arg("calendar_connected","boolean","日历当前是否关联",True)
C.arg("tastes","array","每位参与者各自给出的口味描述",["面","清淡"],minItems=1,maxItems=20,items={"type":"string"})
t=C.tool
C.stage(COMMERCE+"food_menu","从 items 或候选记录读取 item_ref，用 food.price_breakdown 算含费价；选餐仍到原场景核价。",
        "仅有 F11、F12、F13 三款本地菜单。没有匹配项返回空列表，请调整口味、预算或截止。")
t("lunch_options","按预算和截止选午餐","按含配送费总价、最晚 ETA 和口味比较，保留逐项淘汰原因。","40 元以内，12 点半前送到，清淡一点。",
  "area_ref budget_fen deliver_before preferences? as_of?","eligible:array:合格记录含 item_ref、specs、金额、eta_window、reason|excluded:array:排除记录附 reasons 代码|area_ref:string:公开区域引用|budget_fen:integer:输入预算（分）|deliver_before:string:送达截止",listing,
  handoff="从 eligible 取 item_ref、specs[0]，与 budget_fen、deliver_before 传 food.quote_request；档案许可须从原场景取得。")
t("menu_index","列出在售菜单","列出本地初始菜单所有餐品和门店，供用户点名。","今天午休能点哪些餐？","",
  "items:array:每项含 item_ref、name、store_ref",lambda:mapped(lambda i,m:dict(item_ref=i,name=m.name,store_ref=m.store)))
t("search_menu","按文字搜餐","按菜名、店名及口味标签做子串检索。","名字里带饭的有哪些？","keyword",
  "items:array:匹配的 item_ref 与 name",lambda keyword:[dict(item_ref=i,name=m.name) for i,m in MEALS.items() if keyword.casefold() in " ".join((m.label,m.name,*m.tags)).casefold()])
t("menu_card","读取餐品详情","返回指定餐品的门店、口味标签、可选规格和目录单价。","让我看看鸡肉饭的详情。","item_ref",
  "card:object:餐品引用、门店、名称、单价、口味与规格",lambda item_ref:dict(item_ref=item_ref,name=meal(item_ref).name,store_ref=meal(item_ref).store,food_fen=price(item_ref),tags=list(meal(item_ref).tags),specs=list(specs(item_ref))))
t("store_menu","查看同店菜单","按门店编号限定菜单，便于用户在同一店选择。","午间厨房能点哪几种？","store_ref",
  "items:array:本店的 item_ref 与 name",lambda store_ref:[dict(item_ref=i,name=m.name) for i,m in MEALS.items() if m.store==store_ref])
t("store_directory","查菜单门店目录","将菜单按门店去重，列出门店标识与显示名。","附近演示区域有哪些餐厅？","area_ref",
  "area_ref:string:公开区域引用|stores:array:store_ref、store_name 的列表",lambda area_ref:(area_ref,mapped(lambda i,m:dict(store_ref=m.store,store_name=m.label))))
t("taste_candidates","按口味标签筛餐","按用户偏好与夹具标签匹配，返回命中的原标签。","有哪些菜标了清淡？","preferences",
  "items:array:item_ref、matched_tags 列表",lambda preferences:[dict(item_ref=i,matched_tags=[tag for tag in m.tags if tag in preferences.lower()]) for i,m in MEALS.items() if matches(m,preferences)])
t("spec_candidates","查同时支持多种规格的餐品","取要求的规格集合，保留能提供全部规格的餐品。","我和同事一个要标准，一个要少饭，哪款都能选？","required_specs",
  "item_refs:array:满足所有规格要求的餐品号",lambda required_specs:[i for i,m in MEALS.items() if set(required_specs)<=set(m.specs)])
t("spec_switch","检查同餐规格替换","检查旧规格与新规格是否合法，指出是否需要为变更后的选择重新核价。","鸡肉饭能不能由标准份改成少饭？","item_ref spec new_spec",
  "available:boolean:新旧规格均存在|requote:boolean:合法且规格改变时重报",lambda item_ref,spec,new_spec:(spec in specs(item_ref) and new_spec in specs(item_ref),spec!=new_spec and {spec,new_spec}<=specs(item_ref).keys()))
t("fee_cap_options","按配送费上限筛门店","筛出单次配送费不超过指定金额的门店。","只看配送费四块以内的店。","max_fee_fen",
  "stores:array:store_ref、delivery_fen",lambda max_fee_fen:[dict(store_ref=m.store,delivery_fen=m.fee) for m in MEALS.values() if m.fee<=max_fee_fen])
t("tag_coverage","汇总候选口味覆盖","对给定候选汇总每个可用口味标签及餐品号。","这几份候选分别覆盖哪些口味？","item_refs",
  "tags:object:口味标签对应可选餐品号列表",lambda item_refs:{tag:[i for i in dict.fromkeys(item_refs) if tag in meal(i).tags] for tag in sorted({t for i in item_refs for t in meal(i).tags})})
t("substitute_meals","停售后的替代候选","选出其他餐品按单份含费价差排序，便于缺货时重选。","这份没了，找个价格最接近的。","item_ref",
  "alternatives:array:按绝对价差升序列出 item_ref、delta_fen",lambda item_ref:sorted([dict(item_ref=i,delta_fen=amount(i)-amount(item_ref)) for i in MEALS if i!=item_ref],key=lambda r:abs(r["delta_fen"])))
t("food_fee_ratio","计算餐单配送费占比","用含费总额作分母，计算配送费所占基点数。","配送费占这顿午饭的多少？","item_ref quantity",
  "fee_bps:integer:配送费占含费总额的万分比（四舍五入）",lambda item_ref,quantity:round(delivery(item_ref)*10000/amount(item_ref,quantity)))
t("fee_ratio_screen","按配送费占比筛餐","在给定份数下筛选配送费占比低于用户上限的餐品。","运费别超过总价的百分之十三，有哪些？","quantity fee_limit_percent",
  "item_refs:array:符合占比上限的餐品编号",lambda quantity,fee_limit_percent:[i for i in MEALS if delivery(i)*100<=fee_limit_percent*amount(i,quantity)])
t("value_ranking","按整单到手价排序","在给定份数下比较不同餐品的含费总价。","我想订两份，哪家总价最便宜？","quantity",
  "items:array:按总价排序的 item_ref、total_fen",lambda quantity:sorted(mapped(lambda i,m:dict(item_ref=i,total_fen=amount(i,quantity))),key=lambda r:r["total_fen"]))
t("per_meal_cap","反推可接受餐品单价","先扣除配送费，再把可用餐款分摊到每份。","留出配送费，每份餐本身最多花几块？","item_ref budget_fen quantity",
  "max_food_fen:integer:每份餐品允许的最大单价（分）|fee_covered:boolean:预算能否覆盖配送费",lambda item_ref,budget_fen,quantity:(max(0,(budget_fen-delivery(item_ref))//quantity),budget_fen>=delivery(item_ref)))
t("quantity_upgrade_cost","计算加份差价","同一餐品和同一门店配送单下比较新旧份数的整单差价。","从一份加到两份要补多少？","item_ref quantity target_quantity",
  "extra_fen:integer:更新后减更新前总价，可为负",lambda item_ref,quantity,target_quantity:amount(item_ref,target_quantity)-amount(item_ref,quantity))
t("delivery_saving","合并同餐份数可省配送费","对比同款分开下单与同店一单的配送费。","大家点同一份餐，合单能省多少配送费？","item_ref quantity",
  "saved_fen:integer:合并相同餐品单据节省的配送费（分）",lambda item_ref,quantity:delivery(item_ref)*(quantity-1))
t("multi_store_estimate","多店餐单费用估算","每个餐品引用计一份，按门店聚合且单店计一次配送费。","三个人点不同的餐，合起来的配送费是多少？","item_refs",
  "food_fen:integer:各份菜价合计|delivery_fen:integer:各店配送费合计|total_fen:integer:跨店预算估计",
  lambda item_refs:(sum(map(price,item_refs)),sum({meal(i).store:delivery(i) for i in item_refs}.values()),sum(map(price,item_refs))+sum({meal(i).store:delivery(i) for i in item_refs}.values())),
  handoff="按 store_ref 拆成单店单品并逐单核价；跨店总额只用于预算估计。")
t("group_purchase_capacity","小组预算与库存联合上限","同时考虑单笔预算、库存和实际每人一份的需求。","组里三个人，一共这些钱最多能点几人的？","item_ref spec budget_fen people",
  "served:integer:可满足人数|unserved:integer:未覆盖人数",
  lambda item_ref,spec,budget_fen,people:group_capacity(item_ref,spec,budget_fen,people))


def group_capacity(item_ref,spec,budget_fen,people):
    if spec not in specs(item_ref):
        raise ValueError("重新选择有库存的餐品规格")
    n=min(people,specs(item_ref)[spec],max(0,(budget_fen-delivery(item_ref))//price(item_ref)))
    return n,people-n


C.stage(COMMERCE+"_meal_eta","将 delivery_window.end_at 或 deliver_before 传 food.lunch_options 或原外卖报价；与会议开始前的用餐时间对照。",
        "缺少日历时手填带时区的截止；超时则换更快餐品、减少份数或调整用餐时间。")
t("dispatch_batch","定位配送批次","将观察时刻向下对齐五分钟批次，并受目标日期正午首批限制。","我现在选餐，会按哪一批配送？","as_of deliver_before",
  "dispatch_at:string:参与 ETA 推算的批次起点",lambda as_of,deliver_before:iso(batch(as_of,deliver_before)))
t("eta_window","估算所选餐品送达窗","叠加餐品的区间耗时及加份的制作时间。","两份鸡肉饭最早和最晚几时到？","item_ref quantity as_of deliver_before",
  "delivery_window:object:start_at 最早及 end_at 最晚带时区时刻",window)
t("latest_margin","最迟送达余量","计算餐品最晚到达距用户截止的完整分钟数，负数表示预计超时。","如果按最晚送达算，还剩几分钟？","item_ref quantity as_of deliver_before",
  "margin_minutes:integer:截止减最晚送达，可负",lambda item_ref,quantity,as_of,deliver_before:minutes(deliver_before,window(item_ref,as_of,deliver_before,quantity)["end_at"]))
t("uncertainty_span","餐品送达窗宽度","计算 ETA 上下界之差，衡量到达时间波动范围。","这家给的预计时间前后能差多久？","item_ref",
  "spread_minutes:integer:最晚减最早送达所差分钟数",lambda item_ref:meal(item_ref).eta[1]-meal(item_ref).eta[0])
t("deadline_from_meeting","从会议倒推送餐截止","由日历会议开始减去用户保留的用餐时间。","12 点 40 开会，留十分钟吃饭，几点前要送到？","meeting_at meal_minutes",
  "deliver_before:string:可传菜单查询的带时区截止",lambda meeting_at,meal_minutes:shift(meeting_at,-meal_minutes),
  source="app/scenes/calendar.py:_events",handoff="将 deliver_before 传 food.lunch_options，同时传 area_ref 与 budget_fen。")
t("dining_time","从到餐推算用餐时长","用会议时刻减去单品最晚到达时刻，测算能坐下来吃多久。","按最晚送到，我开会前还能吃几分钟？","item_ref quantity as_of deliver_before meeting_at",
  "meal_minutes:integer:最晚到餐至开会的分钟数，可负",lambda item_ref,quantity,as_of,deliver_before,meeting_at:minutes(meeting_at,window(item_ref,as_of,deliver_before,quantity)["end_at"]))
t("deadline_change","比较截止时间调整","比较新旧截止，确定新可选与不再可选的单份餐品。","会议提前后哪些餐要从候选里去掉？","old_deadline deliver_before as_of",
  "added:array:新增可按时到达的餐品号|removed:array:不再能按时到达的餐品号",
  lambda old_deadline,deliver_before,as_of:changed_deadline(old_deadline,deliver_before,as_of))
t("arrival_ranking","按到餐时间排序","对多种候选按最迟送达时刻排序，优先列上界最早的方案。","先列最快能送来的两家。","quantity as_of deliver_before count",
  "items:array:最晚送达排序后的 item_ref、end_at",lambda quantity,as_of,deliver_before,count:sorted(mapped(lambda i,m:dict(item_ref=i,end_at=window(i,as_of,deliver_before,quantity)["end_at"])),key=lambda r:r["end_at"])[:count])
t("guaranteed_buffer","筛选保留时间余量的餐","在截止前额外预留时间，筛出即使按最迟时刻仍有余量的餐品。","提前三分钟送到才保险，有哪些？","as_of deliver_before quantity buffer_minutes",
  "item_refs:array:满足额外缓冲的餐品引用",lambda as_of,deliver_before,quantity,buffer_minutes:[i for i in MEALS if minutes(deliver_before,window(i,as_of,deliver_before,quantity)["end_at"])>=buffer_minutes])
t("time_limited_quantity","倒推按时送达的最大份数","用每加一份增加两分钟的规则从最晚时限反推数量，再限制到所选规格库存。","这道餐最多一次点几份还能准时？","item_ref spec as_of deliver_before",
  "max_quantity:integer:同时符合时限和规格库存的最大份数",lambda item_ref,spec,as_of,deliver_before:time_quantity(item_ref,spec,as_of,deliver_before))
t("party_deadline","小组统一送齐时刻","按所选每款餐的实际出现次数核算 ETA，取各单最晚到达的最大值。","大家都能拿到饭要等到几点？","item_refs as_of deliver_before",
  "all_arrived_by:string:最后一款的最迟送达时间",lambda item_refs,as_of,deliver_before:max(window(i,as_of,deliver_before,item_refs.count(i))["end_at"] for i in set(item_refs)))
t("handover_wait","估计同组取餐等待","算出各餐最迟送达之间的时间差供一起取餐时参考。","一起取这几份饭，先到的要等多久？","item_refs as_of deliver_before",
  "spread_minutes:integer:各单最晚送达时刻跨度",lambda item_refs,as_of,deliver_before:spread([window(i,as_of,deliver_before,item_refs.count(i))["end_at"] for i in set(item_refs)]))
t("calendar_fallback","决定午休截止的取值方式","选择从关联日历获取会议窗，或由用户直接填写送达截止。","我把日历关了，午餐该怎么继续查？","calendar_connected",
  "method:string:query_calendar 或 ask_deadline|needed:array:仍需取得的字段名",lambda calendar_connected:("query_calendar",["meeting_at","meal_minutes"]) if calendar_connected else ("ask_deadline",["deliver_before"]),
  source="app/scenes/calendar.py:events",handoff="method=ask_deadline 时取用户的 deliver_before；两种来源都交 food.lunch_options。")


def changed_deadline(old,new,at):
    def good(limit):
        return {i for i in MEALS if dt(window(i,at,limit)["end_at"])<=dt(limit)}
    before,after=good(old),good(new)
    return sorted(after-before),sorted(before-after)


def time_quantity(i,s,at,limit):
    if s not in specs(i):
        raise ValueError("规格不存在")
    room=minutes(limit,window(i,at,limit)["end_at"])
    return min(specs(i)[s],max(0,1+room//2))


def spread(times):
    return minutes(max(times),min(times))


C.stage(COMMERCE+"food_menu","将通过筛选的 item_ref 交 food.menu_card 查看规格，再交 food.quote_request 准备核价。",
        "候选不足时返回空集或具体缺口。仅调整用户接受的预算和时限，之后重新查菜单。")
t("explain_exclusion","解释单项餐品为何落选","分别测算超过预算的金额、最迟超时分钟及缺货，定位该规格未入选原因。","面套餐到底是贵了，还是来不及？","item_ref spec quantity budget_fen as_of deliver_before",
  "over_fen:integer:超支金额|late_minutes:integer:超过截止分钟|stock_shortfall:integer:库存缺口",
  lambda item_ref,spec,quantity,budget_fen,as_of,deliver_before:(max(0,amount(item_ref,quantity)-budget_fen),max(0,-minutes(deliver_before,window(item_ref,as_of,deliver_before,quantity)["end_at"])),max(0,quantity-specs(item_ref).get(spec,0))))
t("cheapest_on_time","找准时方案的最低预算","只保留能按时送达的单份候选，给出最低所需含费预算。","想保证准时，至少要留多少钱？","as_of deliver_before",
  "options:array:最低价及时选项，含 item_ref、total_fen",lambda as_of,deliver_before:extreme(as_of,deliver_before,None,True))
t("earliest_on_budget","算预算内最早保证到餐时间","只按预算过滤候选，再选最迟送达最早的一组。","四十元以内最早能保证几点到？","budget_fen as_of deliver_before",
  "options:array:含 item_ref、end_at 的并列最快选项",lambda budget_fen,as_of,deliver_before:extreme(as_of,deliver_before,budget_fen,False))
t("pareto_menu","比较费用与时效折中","剔除被其他方案在价格与最迟到达两项同时压过的单份候选。","保留值得比较的几家，同价但更慢的不用列。","as_of deliver_before",
  "items:array:费用时效非劣的 item_ref、total_fen、end_at",lambda as_of,deliver_before:frontier(as_of,deliver_before))
t("pair_difference","对比两餐的价差和时差","同时比较另一候选相对首选的整单价差和最迟到达差。","蔬菜饭比鸡肉饭便宜多少，晚几分钟？","item_ref other_item quantity",
  "extra_fen:integer:第二餐减第一餐总价|extra_minutes:integer:第二餐减第一餐最迟耗时",
  lambda item_ref,other_item,quantity:(amount(other_item,quantity)-amount(item_ref,quantity),meal(other_item).eta[1]-meal(item_ref).eta[1]))
t("budget_only","若仅放宽时限的可选项","列出预算内但晚于截止的餐品及需放宽的分钟数。","如果愿意等久点，有哪些原本买得起的？","budget_fen deliver_before as_of",
  "items:array:预算内超时项含 item_ref、extend_minutes",lambda budget_fen,deliver_before,as_of:[dict(item_ref=i,extend_minutes=minutes(window(i,as_of,deliver_before)["end_at"],deliver_before)) for i in MEALS if amount(i)<=budget_fen and dt(window(i,as_of,deliver_before)["end_at"])>dt(deliver_before)])
t("time_only","若仅放宽预算的可选项","列出能按时到达、仅因金额被排除的餐品及差额。","只要能赶上会，多花多少钱能换一道菜？","budget_fen deliver_before as_of",
  "items:array:按时超支项含 item_ref、extend_fen",lambda budget_fen,deliver_before,as_of:[dict(item_ref=i,extend_fen=amount(i)-budget_fen) for i in MEALS if amount(i)>budget_fen and dt(window(i,as_of,deliver_before)["end_at"])<=dt(deliver_before)])
t("taste_tradeoff","量化口味偏好的额外等待","将偏好命中项与任意最快供餐项比较，给出最少需多等多久。","为了点到清淡的，至少要多等几分钟？","preferences",
  "matches:array:匹配的 item_ref、extra_minutes（相对最快餐）",lambda preferences:[dict(item_ref=i,extra_minutes=m.eta[1]-min(n.eta[1] for n in MEALS.values())) for i,m in MEALS.items() if matches(m,preferences)])
t("out_of_stock_substitute","缺货时按原预算截止改选","剔除原餐品后按同一预算与截止挑选其余可交付选项。","鸡肉饭没货了，照刚才的预算和时间换一家。","item_ref area_ref budget_fen deliver_before as_of",
  "items:array:符合原约束的替代菜单记录",lambda item_ref,**x:[r for r in listing(**x)[0] if r["item_ref"]!=item_ref and meal(item_ref)])
t("selection_rank","重建用户点选的候选序位","在已按口味、时限及预算生成的有效列表中定位指定餐品。","我刚挑的鸡肉饭排在这组推荐的第几个？","item_ref area_ref budget_fen deliver_before preferences as_of",
  "position:integer:候选中从1开始的名次，0代表未入选",lambda item_ref,**x:next((n for n,r in enumerate(listing(**x)[0],1) if r["item_ref"]==item_ref),0))
t("menu_request","准备公开菜单查询参数","组装不含收货地址的餐品比较请求，交给原场景接口。","只查菜单，不用把地址给商家。","area_ref budget_fen deliver_before preferences",
  "body:object:area_ref、budget_fen、deliver_before、preferences",
  lambda area_ref,budget_fen,deliver_before,preferences:dict(area_ref=area_ref,budget_fen=budget_fen,deliver_before=iso(dt(deliver_before)),preferences=preferences),
  handoff="将 body 交 POST /api/scene/food/options；eligible[].item_ref 可用于挑选规格。")


def extreme(at,limit,budget,cheapest):
    rows=[dict(item_ref=i,total_fen=amount(i),end_at=window(i,at,limit)["end_at"]) for i in MEALS]
    rows=[r for r in rows if (dt(r["end_at"])<=dt(limit) if cheapest else r["total_fen"]<=budget)]
    k="total_fen" if cheapest else "end_at"
    best=min((r[k] for r in rows),default=None)
    return [r for r in rows if r[k]==best]


def frontier(at,limit):
    rows=[dict(item_ref=i,total_fen=amount(i),end_at=window(i,at,limit)["end_at"]) for i in MEALS]
    return [a for a in rows if not any(b["total_fen"]<=a["total_fen"] and b["end_at"]<=a["end_at"] and
            (a["total_fen"],a["end_at"])!=(b["total_fen"],b["end_at"]) for b in rows)]


C.stage(COMMERCE+"food_quote","将 item_ref、spec、quantity、deliver_before 等在原场景 /api/scene/food/quotes 重核；签发报价后再交银行确认。",
        "规格、份数、地址许可或送达保证不满足时回菜单。目录草稿不能替代有效报价或授权。")
t("quote_request","准备外卖核价请求","验证本地规格、份数和预算，绑定本次配送地址许可引用和时限。","我选好一份鸡肉饭了，帮我整理核价资料。",
  "item_ref spec quantity address_ref grant_ref deliver_before budget_fen","body:object:供原 food/quotes 验证的餐品、规格、数量、地址与许可引用、截止和预算",body)
t("packed_selection","生成无需地址的点选摘要","按门店、餐品、规格、数量展示本单选择供先行核对。","不显示地址，先让我看一下点了什么。","item_ref spec quantity",
  "selection:object:store_ref、item_ref、name、spec、quantity",lambda item_ref,spec,quantity:selection(item_ref,spec,quantity))
t("stock_safe_quantity","保留门店余量后的可选份数","从规格快照扣除用户希望保留的份数，得出可选择的上限。","还想给别人留两份，我最多能点多少？","item_ref spec desired_left",
  "max_quantity:integer:扣除指定保留量后的可点份数",lambda item_ref,spec,desired_left:max(0,quantity_available(item_ref,spec)-desired_left))
t("group_by_store","把多人意向按门店拆单","聚合重复餐品，按门店生成各自的单品和份数，以便分开核价。","把大家点的餐按店拆好。","item_refs",
  "orders:array:各门店的 store_ref、item_ref、quantity",lambda item_refs:[dict(store_ref=meal(i).store,item_ref=i,quantity=item_refs.count(i)) for i in dict.fromkeys(item_refs)])
t("batch_quantity_check","检查团餐每个规格备货","统一按标准规格，逐项对照组内重复选择的数量与门店库存。","我们这组人全点标准份，哪份会缺？","item_refs",
  "items:array:每种餐的 item_ref、requested、shortfall",lambda item_refs:[dict(item_ref=i,requested=item_refs.count(i),shortfall=max(0,item_refs.count(i)-quantity_available(i,"standard"))) for i in dict.fromkeys(item_refs)])
t("quantity_retime","改份数后重新估算送达","比较原数量与新数量的最晚送达，以及是否从按时变为超时。","改成三份会不会反而赶不上？","item_ref quantity target_quantity as_of deliver_before",
  "before:string:原最晚送达|after:string:新最晚送达|still_on_time:boolean:新数量是否按时",
  lambda item_ref,quantity,target_quantity,as_of,deliver_before:(window(item_ref,as_of,deliver_before,quantity)["end_at"],window(item_ref,as_of,deliver_before,target_quantity)["end_at"],dt(window(item_ref,as_of,deliver_before,target_quantity)["end_at"])<=dt(deliver_before)))
t("quote_deadline_intersection","计算选餐与报价双重截止","取价款有效期与用户收餐时限之中较早者，界面可据此停止等待选择。","报价快过期还是用餐截止更早？","valid_until deliver_before",
  "stop_at:string:两个截止中的较早时刻|limiting_factor:string:quote 或 delivery_deadline",
  lambda valid_until,deliver_before:(iso(min(dt(valid_until),dt(deliver_before))),"quote" if dt(valid_until)<=dt(deliver_before) else "delivery_deadline"))
t("merchant_terms","展示餐品取消条款","按餐品门店展示本地原单所载制作前取消及原路退款条款。","这份饭什么时候还能取消？","item_ref",
  "store_ref:string:门店引用|terms:string:制作前取消规则",lambda item_ref:(meal(item_ref).store,TERMS),source=COMMERCE+"_food_facts")


def quantity_available(item_ref,spec):
    if spec not in specs(item_ref):
        raise ValueError("此餐品不支持该规格")
    return specs(item_ref)[spec]


def selection(item_ref,spec,quantity):
    quantity_available(item_ref,spec)
    return dict(store_ref=meal(item_ref).store,item_ref=item_ref,name=meal(item_ref).name,spec=spec,quantity=quantity)


C.stage(COMMERCE+"_fulfillment","用 order_id 到原场景查单；预计阶段仅供演示排程。退款必须另行取得原单售后报价并在银行确认。",
        "没有原单、已过制作节点或银行状态不匹配时仅展示现有状态；通过原单号查银行和机构消息。")
def events(x):
    return timeline(x["item_ref"],x["quantity"],x["as_of"],x["deliver_before"])


def during(x):
    rows=[r for r in events(x) if dt(r["at"])<=dt(x["observed_at"])]
    return rows[-1]["state"] if rows else "not_started"


timeline_args="item_ref quantity as_of deliver_before"
t("fulfillment_timeline","生成餐单履约时间表","根据承诺送达窗计算接单、制作、配送和送达四个演示节点。","店家接单后大概按什么进度走？",timeline_args,
  "steps:array:各阶段 state 与预计 at",lambda **x:events(x))
t("status_at","按时刻查看餐单进度","在指定观察时刻找出已经到达的最后一个演示节点。","如果我 12 点 16 分来看，饭做到哪儿了？",timeline_args+" observed_at",
  "provider_state:string:观察时刻的履约阶段",lambda **x:during(x))
t("next_checkpoint","查餐单下个履约节点","找出观察时刻之后第一条预计状态变化。","商家状态下一次什么时候变？",timeline_args+" observed_at",
  "next:array:至多一条 state 与 at；已完结为空",lambda **x:[r for r in events(x) if dt(r["at"])>dt(x["observed_at"])][:1])
t("cancel_cutoff","推算厨房开始制作节点","以制作开始时刻作为自助取消的排程上限。","想取消的话最晚要在几点以前？",timeline_args,
  "cancel_before:string:必须早于此制作节点再向原单询价",lambda **x:events(x)[1]["at"])
t("delivery_countdown","计算预计剩余配送时间","按观察时刻到承诺最晚送达时间推算剩余分钟。","这份饭按最晚预计还要多久？",timeline_args+" observed_at",
  "remaining_minutes:integer:到送达上界的分钟数（至少零）",lambda **x:max(0,minutes(events(x)[-1]["at"],x["observed_at"])))
t("cancel_eligibility","餐单取消条件判别","同时要求原单已付、商户仍处接单阶段且有未退余额，输出阻碍原因。","饭还没做，能撤单吗？","bank_state provider_state paid_fen refunded_fen reserved_fen",
  "reasons:array:禁止办理的原因；空列表表示可去询价",
  lambda bank_state,provider_state,paid_fen,refunded_fen,reserved_fen:[msg for msg,block in (("银行未处于已付状态",bank_state!="paid"),("已开始制作或订单未接单",provider_state!="accepted"),("已无可退余额",paid_fen<=refunded_fen+reserved_fen)) if block],source=COMMERCE+"_aftersale_facts")
t("packing_wait","计算接单至制作等待","从模拟接单时刻到开始制作时刻，推算排队时间。","店家接单后多久才开始做？",timeline_args,
  "waiting_minutes:integer:接单到制作的间隔分钟",lambda **x:minutes(events(x)[1]["at"],events(x)[0]["at"]))
t("kitchen_duration","推算制作至骑手取餐间隔","根据制作节点和配送节点核算预计备餐耗时。","这单厨房做餐需要多长时间？",timeline_args,
  "preparation_minutes:integer:制作至配送间隔（分钟）",lambda **x:minutes(events(x)[2]["at"],events(x)[1]["at"]))
t("rider_duration","估计骑手配送路段时长","从预计进入配送状态到最晚送达时刻单独取送餐路段。","骑手拿到餐后大概要送多久？",timeline_args,
  "ride_minutes:integer:从开始配送至最晚送达的分钟数",lambda **x:minutes(events(x)[3]["at"],events(x)[2]["at"]))


C.stage(COMMERCE+"food_menu","将可接受的 item_ref、quantity、budget_fen 或 deliver_before 带回 food.lunch_options 重选。",
        "条件没有交集时返回空集；分别向用户说明人数、预算、用餐时间中的限制。")
t("meal_party_portions","为混合口味配餐","按不同成员的口味词为每人找出符合偏好且没有超过人均预算的餐品。","同事想吃面，我想吃清淡的，分别能点什么？","tastes budget_fen",
  "choices:array:每人的 taste 与可选 item_refs",lambda tastes,budget_fen:[dict(taste=a,item_refs=[i for i,m in MEALS.items() if matches(m,a) and amount(i)<=budget_fen]) for a in tastes])
t("order_deadline","倒推最后可用配送批次","按最慢到餐耗时和份数反推仍能按期送达的最后五分钟配送批次。","若要准时，最后哪一批还来得及？","item_ref quantity deliver_before",
  "batches:array:可行时给一个最后 dispatch_at；赶不上首批时为空",lambda item_ref,quantity,deliver_before:last_batch(item_ref,quantity,deliver_before))
t("earliest_feasible_start","早到窗口与截止交叠","当最晚到达超过截止，区分整窗超时和部分可能赶上。","面套餐是不是有可能赶上，但不能保证？","item_ref quantity as_of deliver_before",
  "certainty:string:guaranteed、possible 或 impossible",lambda item_ref,quantity,as_of,deliver_before:certainty(window(item_ref,as_of,deliver_before,quantity),deliver_before))
t("fee_anatomy","比较两家配送收费的影响","区分两家餐品基础价差与配送费差对总价比较的贡献。","为什么两份饭菜钱不一样，到手却同价？","item_ref other_item",
  "food_delta_fen:integer:第二款与第一款餐品单价差|delivery_delta_fen:integer:第二店与第一店配送费差",
  lambda item_ref,other_item:(price(other_item)-price(item_ref),delivery(other_item)-delivery(item_ref)))
t("taste_switch_cost","比较改选口味的最低差价","以当前选择为基准，对能满足新口味的菜单找最低含费价差。","我改成吃素的，比现在的选择贵还是便宜？","item_ref preferences quantity",
  "best:array:满足新口味的最低价 item_ref 与 delta_fen",
  lambda item_ref,preferences,quantity:best_taste(item_ref,preferences,quantity))
t("max_party_menu","筛出可整组准时供餐的菜单","要求同店同款同时覆盖人数、总预算、库存和会议前送达。","三个人都要一份、总价不能超，哪些店能按时做齐？","people budget_fen as_of deliver_before",
  "items:array:合格 item_ref、quantity、total_fen",lambda people,budget_fen,as_of,deliver_before:[dict(item_ref=i,quantity=people,total_fen=amount(i,people)) for i in MEALS if people<=10 and amount(i,people)<=budget_fen and time_quantity(i,"standard",as_of,deliver_before)>=people])
t("first_batch_menu","查午间首批最早出餐窗口","按目标日期的正午首批，列出所有餐品单份到达区间供提前计划。","明天中午首批餐大概分别几点能到？","deliver_before",
  "items:array:item_ref 与首批 start_at、end_at",lambda deliver_before:mapped(lambda i,m:dict(item_ref=i,**window(i,iso(dt(deliver_before).replace(hour=12,minute=0,second=0,microsecond=0)),deliver_before))))
t("deadline_recovery_quantity","从超时团餐中找减量方案","找出仍能赶上截止的可保留份数，并明确需另行安排的份数。","原来要的这几份来不及，减到几份可以？","item_ref spec quantity as_of deliver_before",
  "keep:integer:可准时配送份数|reassign:integer:应另行安排的份数",
  lambda item_ref,spec,quantity,as_of,deliver_before:(min(quantity,time_quantity(item_ref,spec,as_of,deliver_before)),max(0,quantity-time_quantity(item_ref,spec,as_of,deliver_before))))
t("ready_for_refund_quote","核对已取消餐单的对账动作","用商户已取消和银行退款处理状态组合决定刷新原售后单或查原购买单。","餐厅说撤单了，下一步该查哪笔记录？","bank_state provider_state",
  "lookup:string:refund_order、original_order 或 credited_receipt",
  lambda bank_state,provider_state:"credited_receipt" if bank_state=="refunded" else ("refund_order" if provider_state=="cancelled" or bank_state=="refund_pending" else "original_order"),
  source=COMMERCE+"reconcile",handoff="lookup=refund_order 时查已存在的售后 order_id；到账凭证以银行回执为准。")


def last_batch(item_ref,quantity,limit):
    latest=dt(limit)-timedelta(minutes=meal(item_ref).eta[1]+2*(quantity-1))
    floor=latest.replace(minute=latest.minute//5*5,second=0,microsecond=0)
    noon=dt(limit).replace(hour=12,minute=0,second=0,microsecond=0)
    return [{"dispatch_at":iso(floor)}] if floor>=noon else []


def certainty(w,limit):
    if dt(w["end_at"])<=dt(limit):
        return "guaranteed"
    return "possible" if dt(w["start_at"])<=dt(limit) else "impossible"


def best_taste(item_ref,preferences,quantity):
    base=amount(item_ref,quantity)
    candidates=[dict(item_ref=i,delta_fen=amount(i,quantity)-base) for i,m in MEALS.items() if matches(m,preferences)]
    low=min((r["delta_fen"] for r in candidates),default=None)
    return [r for r in candidates if r["delta_fen"]==low]


TOOLS=C.tools
