"""商城模拟工具。商品与商户直接取 core_mock.shops，库存采用场景初始尺码夹具。"""
from collections import Counter, defaultdict
from dataclasses import replace
from datetime import date, datetime, time, timedelta

from ..core_mock import shops
from .commerce_catalog import API, BANK, COMMERCE, NOON, SHOPS, ZONE, Catalog, common, dt, iso, minutes, shift


CAT = {i.sku:i for i in shops.CATALOG}
SHOE_STOCK = {
    "S301":{"38":6,"39":6,"40":8,"41":8,"42":8,"43":4,"44":0},
    "S302":{"38":4,"39":4,"40":4,"41":4,"42":4,"43":2},
    "S303":{"36":4,"37":4,"38":6,"39":6,"40":6,"41":6,"42":0,"43":4},
}


def item(sku):
    if sku not in CAT:
        raise ValueError("未找到 SKU，请从当前商品目录重新选择")
    return CAT[sku]


def merchant(ref):
    if ref not in shops.SHOPS:
        raise ValueError("未找到此演示商户")
    return shops.SHOPS[ref]


def shop(sku):
    return merchant(item(sku).shop_id)


def price(sku):
    return item(sku).price_fen


def sizes(sku):
    item(sku)
    return SHOE_STOCK.get(sku,{"standard":12})


def stock(sku,size):
    if size not in sizes(sku):
        raise ValueError("该 SKU 不支持所选尺码，请查询尺码表")
    return sizes(sku)[size]


def products(cat):
    aliases={"鞋":"shoes","鞋服":"shoes","运动鞋":"shoes","步行鞋":"shoes"}
    norm=aliases.get(cat,cat)
    if norm not in shops.CATEGORY_LABELS:
        raise ValueError("品类不存在，请先查看品类目录")
    return shops.catalog(norm)


def card(i):
    return dict(sku=i.sku,name=i.name,price_fen=i.price_fen,merchant_ref=i.shop_id)


def read_date(s):
    try:
        return date.fromisoformat(s)
    except ValueError:
        raise ValueError("日期需为 YYYY-MM-DD") from None


def delivery(sku,as_of,wanted=None):
    at=dt(as_of)
    q=shops.quote_item(sku,delivery_date=read_date(wanted) if wanted else None,at=at)
    if not q:
        raise ValueError("SKU 不存在，请返回目录")
    if q.shop.slot==shops.INSTANT:
        return {"start_at":iso(at),"end_at":iso(at)}
    if wanted is not None and item(sku).lead_days==0:
        raise ValueError("电子卡请使用即时送达窗口")
    hours=(9,11) if q.shop.id=="GR01" else ((10,12) if q.shop.slot=="上午 10:00–12:00 送达" else (9,18))
    return {k:iso(datetime.combine(q.delivery_date,time(h),tzinfo=ZONE)) for k,h in zip(("start_at","end_at"),hours)}


def walking(max_fen,size):
    shoes=[i for i in products("shoes") if i.price_fen<=max_fen and sizes(i.sku).get(size,0)>0]
    shoes.sort(key=lambda i:("健步" not in i.name,i.price_fen))
    return [dict(**card(i),size=size,reason=i.note) for i in shoes]


def steps(sku,as_of):
    w=delivery(sku,as_of)
    at=dt(as_of)
    if shop(sku).slot==shops.INSTANT:
        return [dict(state="accepted",at=iso(at)),dict(state="delivered",at=iso(at))]
    pending=at+timedelta(minutes=30)
    ship=max(pending,dt(w["start_at"])-timedelta(hours=5))
    return [dict(state=s,at=iso(v)) for s,v in (("accepted",at),("pending_shipment",pending),("shipped",ship),("delivered",dt(w["end_at"])))]


C=Catalog("shop")
C.arg("sku","string","core_mock.shops.CATALOG 的 SKU，如 S303","S303",minLength=1)
C.arg("size","string","尺码文本；非鞋类用 standard","40",minLength=1)
common(C,"sku","size",price,sizes,lambda sku:0)
# 两个领域只共用实际通往地址、资金、报价和原单对账的协议动作。
SHARED = {
    "shop.price_breakdown": "拆分商城商品款与运费",
    "shop.purchase_proposal": "为选定商品报价组装购买提议",
    "shop.refund_proposal": "为商城售后报价准备原路退款提议",
    "shop.funding_query": "准备商城订单的付款来源查询",
    "shop.refund_capacity": "核算商品订单尚可退还的金额",
    "shop.aftersale_request": "按商城原单准备退货询价",
    "shop.quote_time_left": "核对商品报价剩余有效时间",
    "shop.event_dedup": "识别重复的商城履约通知",
    "shop.disclosure_scope": "准备向商城披露收货地址的许可范围",
    "shop.grant_scope_match": "核对商城收货许可与本单是否匹配",
    "shop.settlement_view": "并列展示商城履约与银行结算状态",
    "shop.funding_gap": "试算所选来源支付商城订单的差额",
}
C.tools[:] = [replace(tool, title=SHARED[tool.name]) for tool in C.tools if tool.name in SHARED]
for key,desc,ex in (
    ("category","品类代码，见 category_directory","shoes"),("for_whom","用户指定的收礼对象","妈妈"),
    ("merchant_ref","商户引用，例如 SH01","SH01"),("platform","商户所在平台显示名","京东"),
    ("keyword","SKU、品名、规格说明的检索词","健步"),("preference","可搜索商品名称或描述的偏好词","防滑"),
    ("other_sku","用于对比的第二个 SKU","S301"),("target_size","拟改成的新尺码","42"),
    ("wanted_date","希望送达的当地日期，YYYY-MM-DD","2026-12-01"),
    ("deliver_by","承诺送达截止，带时区","2026-11-29T18:00:00+08:00"),
    ("observed_at","观察机构状态的时刻，带时区","2026-11-29T08:00:00+08:00"),
    ("delivered_at","原订单记录的签收时间，带时区","2026-11-29T18:00:00+08:00"),
    ("category_other","另一个要比较的品类","digital"),("different_merchant","比较的另一商户引用","SH02"),
    ("quote_id","core_mock.shops 签发的目录报价号","QS303-261128T1200-261129"),
    ("after_state","商家售后状态","return_accepted"),("desired_state","希望观察的履约节点","shipped"),
    ("old_sku","旧确认卡中的 SKU","S301"),("old_size","旧确认卡中的尺码","40"),
    ("new_address_ref","更换后的地址档案引用","address-2"),
):
    C.arg(key,"string",desc,ex,minLength=1,maxLength=200)
for key,desc,ex,lo,hi in (
    ("max_fen","用户价格或预算上限（分）",35000,0,1000000000),("min_fen","单价下限（分）",15000,0,1000000000),
    ("limit","候选数限制",3,1,100),("lead_days","可接受最长备货天数",1,0,365),
    ("requested_size","目标欧码整数",42,30,60),("min_stock","每尺码所需最低可用库存",3,1,99),
    ("paid_today_fen","当日其他已经发生的支出（分）",10000,0,1000000000),
    ("daily_limit_fen","由银行当前策略取得的累计阈值（分）",50000,1,1000000000),
    ("gift_budget_fen","礼物采购预算（分）",30000,0,1000000000),
):
    C.arg(key,"integer",desc,ex,minimum=lo,maximum=hi)
for key,desc,ex in (("skus","要比较或采购的 SKU 序列；重复表示多件",["S301","S303"]),
                    ("requested_sizes","顾客指定的多个尺码",["40","42"]),("categories","希望购买的品类代码",["shoes","book"])):
    C.arg(key,"array",desc,ex,minItems=1,maxItems=99,items={"type":"string","minLength":1})
C.arg("activated","boolean","数码商品是否已激活",False)
C.arg("pot_purpose","string","用户所选心愿罐的用途名称","购鞋",minLength=1,maxLength=80)
C.arg("delivery_start","string","原报价配送窗的起始时刻，带时区","2026-11-29T09:00:00+08:00",minLength=1)
C.arg("bound","boolean","电子卡是否已绑定",False)
t=C.tool


C.stage(SHOPS+"catalog","将候选的 sku 交 shop.product_card 或 shop.size_grid；由用户选定款式和尺码后去原场景核价。",
        "当前目录没有的 SKU 或品类会提示重新选择；条件无匹配时返回空候选，可调整搜索或预算。")
t("category_directory","浏览商城品类","返回目录中各品类代码和中文显示名，供下一步选品。","商城能买哪些类目的东西？","",
  "categories:array:各行含 category、label",lambda:[dict(category=k,label=v) for k,v in shops.CATEGORY_LABELS.items()])
t("category_items","按品类展开商品","读取指定品类全量商品与真实夹具中的 SKU、商户和单价。","把鞋服类的东西全部列出来。","category",
  "items:array:sku、name、price_fen、merchant_ref",lambda category:[card(i) for i in products(category)])
t("keyword_search","按型号或商品描述搜索","在 SKU、商品名称及卖点中做不区分大小写的文本匹配。","搜一下目录里写了防滑的商品。","keyword",
  "items:array:命中的 sku、name、price_fen、merchant_ref",lambda keyword:[card(i) for i in CAT.values() if keyword.casefold() in " ".join((i.sku,i.name,i.note)).casefold()])
t("product_card","读取商品规格卡","一次展示商品描述、所属品类、建议对象、商户和基础价格。","S303 具体是什么鞋？","sku",
  "product:object:sku、name、price_fen、merchant_ref、category、description、for_whom",
  lambda sku:{**card(item(sku)),"category":shop(sku).category,"description":item(sku).note,"for_whom":list(item(sku).for_whom)})
t("merchant_profile","查询商户信息","返回商户标识、平台、品类、商户分类码与合作状态。","这件东西是平台自营还是旗舰店卖的？","merchant_ref",
  "merchant:object:merchant_ref、name、platform、mcc、category、whitelisted",
  lambda merchant_ref:dict(merchant_ref=merchant_ref,name=merchant(merchant_ref).name,platform=merchant(merchant_ref).platform,mcc=merchant(merchant_ref).mcc,category=merchant(merchant_ref).category,whitelisted=merchant(merchant_ref).whitelisted),source=SHOPS+"SHOPS")
t("merchant_shelf","浏览单店在售货架","仅列指定商户自己的商品，保留每个 SKU。","这家京东店还卖哪些款？","merchant_ref",
  "items:array:商户在售 sku、name、price_fen、merchant_ref",lambda merchant_ref:[card(i) for i in CAT.values() if i.shop_id==merchant(merchant_ref).id])
t("platform_merchants","按平台查看店铺","按平台显示名列出本地商户及各自品类。","演示商城里京东平台包含哪些店？","platform",
  "merchants:array:merchant_ref、label、category",lambda platform:[dict(merchant_ref=s.id,label=s.label,category=s.category) for s in shops.SHOPS.values() if s.platform==platform],source=SHOPS+"SHOPS")
t("category_merchants","查看品类商户分布","按品类统计各商户有多少在售 SKU。","运动鞋是几家店在卖，每家有几款？","category",
  "counts:object:商户编号到在售款数",lambda category:dict(Counter(i.shop_id for i in products(category))))
t("price_band","按价格区间筛货","同时指定单价下限和上限，在一个品类内筛选符合预算段的商品。","只看 150 到 350 元之间的鞋。","category min_fen max_fen",
  "items:array:区间内商品卡 sku、name、price_fen、merchant_ref",lambda category,min_fen,max_fen:band(category,min_fen,max_fen))
t("category_range","统计品类价格范围","求品类最低和最高目录价以及相差金额。","鞋子从最低到最高相差多少钱？","category",
  "min_fen:integer:品类最低单价|highest_fen:integer:品类最高单价|spread_fen:integer:品类价幅",lambda category:range_stats(products(category)))
t("merchant_price_leader","同品类按店找最低价","对每家店独立选出品类内最低价 SKU，避免同店占满比较卡。","每家鞋店拿一款最便宜的出来比。","category",
  "items:array:每家店的最低价商品卡",lambda category:leaders(products(category)))
t("budget_ladder","展示预算升级阶梯","按目录中的不同价格点标明在该预算可解锁哪些新 SKU。","鞋服预算从低到高，哪几档多出新款？","category",
  "tiers:array:每档 price_fen 与新增的 skus",lambda category:[dict(price_fen=p,skus=[i.sku for i in products(category) if i.price_fen==p]) for p in sorted({i.price_fen for i in products(category)})])
t("rank_gifts","按收礼对象推荐","复用商城候选排序，优先命中收礼对象，再在预算以内返回前几款。","我妈生日，这个品类有什么推荐？","category for_whom max_fen limit",
  "items:array:按推荐顺序列 sku、name、price_fen、merchant_ref",lambda category,for_whom,max_fen,limit:[card(i) for i in shops._ranked(shop(products(category)[0].sku).category,for_whom,max_fen)][:limit],source=SHOPS+"_ranked")
t("occasion_across_categories","跨品类找纪念日礼物","跨多个品类查明示适合收礼人的商品，再按预算过滤。","给妈妈准备生日礼物，鞋或书里有没有合适的？","categories for_whom gift_budget_fen",
  "items:array:各品类中命中收礼人且不超预算的商品卡",
  lambda categories,for_whom,gift_budget_fen:[card(i) for cat in dict.fromkeys(categories) for i in products(cat) if i.price_fen<=gift_budget_fen and any(w in for_whom for w in i.for_whom)])
t("generic_gifts","查通用备选礼物","当用户暂不说明关系时找无特定对象标签的通用商品。","先不按家人身份筛，有什么通用款？","category max_fen",
  "items:array:通用候选的 sku、name、price_fen、merchant_ref",lambda category,max_fen:[card(i) for i in products(category) if not i.for_whom and i.price_fen<=max_fen])
t("feature_filter","按品类卖点挑选","在限定品类内查名称及商品描述中符合用户偏好的款式。","我想要软底的，鞋里帮我找找。","category preference",
  "items:array:命中的 sku 与 description",lambda category,preference:[dict(sku=i.sku,description=i.note) for i in products(category) if preference in i.note+i.name])
t("side_by_side","生成两款商品对照","并排核对名称、商户、价格和备货期，突出规格差异。","把健步鞋和轻跑鞋的参数放一起看看。","sku other_sku",
  "columns:array:两个商品卡及 description、lead_days",lambda sku,other_sku:[{**card(item(s)),"description":item(s).note,"lead_days":item(s).lead_days} for s in (sku,other_sku)])
t("merchant_comparison","两商户政策对照","比较选定两店的送达承诺、退货原文和合作状态。","这两个鞋店的售后和物流有什么区别？","merchant_ref different_merchant",
  "merchants:array:各店 merchant_ref、slot、terms、whitelisted",
  lambda merchant_ref,different_merchant:[dict(merchant_ref=s.id,slot=s.slot,terms=s.refund,whitelisted=s.whitelisted) for s in (merchant(merchant_ref),merchant(different_merchant))],source=SHOPS+"SHOPS")
t("platform_mix","比较候选的渠道分布","按平台聚合所选 SKU 数量，方便用户集中选择配送渠道。","我挑的这些分别在哪个平台？","skus",
  "platforms:object:平台显示名对应 SKU 清单",lambda skus:group_skus(skus,lambda s:shop(s).platform))
t("category_mix","核对清单的品类构成","将购物清单按品类归并并累计件数、商品小计。","这份采购单里的书和鞋分别花多少？","skus",
  "groups:array:各品类 category、units、subtotal_fen",lambda skus:[dict(category=c,units=len(ss),subtotal_fen=sum(map(price,ss))) for c,ss in group_skus(skus,lambda s:shop(s).category).items()])
t("split_merchant_cart","按商户拆采购意向","把混合 SKU 意向按商家拆开，列明每店件数和小计以便分别核价。","我挑的这几样，拆成各商家的单。","skus",
  "baskets:array:每项 merchant_ref、quantities（SKU 到件数）、base_fen",lambda skus:[dict(merchant_ref=k,quantities=dict(Counter(ss)),base_fen=sum(map(price,ss))) for k,ss in group_skus(skus,lambda s:item(s).shop_id).items()])
t("gift_budget_gap","核算组合礼物采购缺口","按所选多个 SKU 及重复件数算总价，和礼物计划预算核对。","生日礼物两样一起买，比预算多多少？","skus gift_budget_fen",
  "total_fen:integer:清单总价|gap_fen:integer:需另行增加预算的金额",lambda skus,gift_budget_fen:(sum(map(price,skus)),max(0,sum(map(price,skus))-gift_budget_fen)))
t("budget_upgrade","查下一档可升级商品","从同品类找高于所选款且金额差最小的升级候选。","比当前这一款再贵一档，要多加多少？","sku",
  "options:array:最近上一价格档的 sku、extra_fen",lambda sku:upgrade(sku))
t("alternate_merchant","换店时找同品类替代","避开原店，从其余商家中找同品类、预算以内的备选。","我不想要这家店，别的店类似款有什么？","sku max_fen",
  "items:array:其他商户可选的商品卡",lambda sku,max_fen:[card(i) for i in products(shop(sku).category) if i.shop_id!=item(sku).shop_id and i.price_fen<=max_fen])


def group_skus(skus,key):
    result=defaultdict(list)
    for s in skus:
        result[key(s)].append(s)
    return dict(result)


def range_stats(items):
    prices=[i.price_fen for i in items]
    return min(prices),max(prices),max(prices)-min(prices)


def band(category,low,high):
    if low>high:
        raise ValueError("最低价不能超过最高价")
    return [card(i) for i in products(category) if low<=i.price_fen<=high]


def leaders(items):
    return [card(min((i for i in items if i.shop_id==s),key=lambda i:i.price_fen)) for s in sorted({i.shop_id for i in items})]


def upgrade(sku):
    higher=[i for i in products(shop(sku).category) if i.price_fen>price(sku)]
    p=min((i.price_fen for i in higher),default=None)
    return [dict(sku=i.sku,extra_fen=i.price_fen-price(sku)) for i in higher if i.price_fen==p]


C.stage(COMMERCE+"_shop_sizes","选中 sku 和 size 后用于 shop.quote_request；尺码售罄时保留原预算换款。",
        "尺码编码用文本；无对应尺码时展示支持的尺码，存在但库存为零则单独标注售罄。")
t("walking_shortlist","按步行偏好筛可买鞋款","用指定尺码过滤有货款，再按健步适用性及单价排序。","我穿 40 码，350 元内挑一双走路穿的鞋。","max_fen size",
  "items:array:sku、size、name、price_fen、merchant_ref、reason",walking,source=COMMERCE+"shop_options")
t("size_grid","读单款完整尺码表","列出包括断码在内的全部规格、夹具数量、是否可选。","这双从小码到大码分别还有多少？","sku",
  "sizes:array:size、stock、available",lambda sku:[dict(size=s,stock=n,available=n>0) for s,n in sizes(sku).items()])
t("size_state","辨别无此尺码或已售罄","区分未生产该尺码、该码卖完、仍有货三种情况。","S303 的 42 码是没做还是卖光了？","sku target_size",
  "state:string:unsupported、sold_out 或 in_stock",lambda sku,target_size:"unsupported" if target_size not in sizes(sku) else ("in_stock" if stock(sku,target_size)>0 else "sold_out"))
t("same_size_replacement","找断码同码换款","保留用户目标尺码，在同品类中寻找原款以外有货的 SKU。","这双断码了，别的款里还有同尺码吗？","sku target_size max_fen",
  "items:array:同码可选 sku、size、price_fen",lambda sku,target_size,max_fen:[dict(sku=i.sku,size=target_size,price_fen=i.price_fen) for i in products(shop(sku).category) if i.sku!=sku and i.price_fen<=max_fen and sizes(i.sku).get(target_size,0)>0])
t("nearest_size","查相邻有货尺码","以欧码数字距离列出本款离目标尺码最近的有货规格，供用户自行确认合脚。","给我看一下这款最接近 42 的可选码。","sku requested_size",
  "nearby:array:最近有货的 size 与码差 distance",lambda sku,requested_size:nearest(sku,requested_size))
t("multiple_sizes","同款多人尺码核算","按每人所选尺码累计需求，列出同款同时满足多人的缺口。","我和家人都想买这款，两个尺码都够吗？","sku requested_sizes",
  "rows:array:每个 size、requested、stock、missing",lambda sku,requested_sizes:[dict(size=s,requested=n,stock=sizes(sku).get(s,0),missing=max(0,n-sizes(sku).get(s,0))) for s,n in Counter(requested_sizes).items()])
t("common_sizes","比较多款共同有货尺码","取各款有货尺码交集，方便在同码条件下换款。","我挑的这两双有哪些码是两双都能买的？","skus",
  "sizes:array:各 SKU 都有货的尺码",lambda skus:sorted(set.intersection(*[{s for s,n in sizes(k).items() if n} for k in skus])))
t("size_depth","查多件同码可购存量","只显示单个尺码库存达到团购所需最低件数的规格。","一个码想买三双，这款哪些码够？","sku min_stock",
  "sizes:array:库存达到下限的 size、stock",lambda sku,min_stock:[dict(size=s,stock=n) for s,n in sizes(sku).items() if n>=min_stock])
t("size_run","识别连续有货码段","把数字尺码连续且有货的部分合并为连续区段，标识断码。","这款鞋中间哪些尺码是连续有货的？","sku",
  "ranges:array:连续数值尺码段的 first、last",lambda sku:size_runs(sku))
t("total_units","汇总款式跨码总库存","汇总 SKU 全部规格库存，区分有货尺码数和断码数。","这款不分尺码一共有几双，断了几个码？","sku",
  "units:integer:所有规格库存之和|active_sizes:integer:有货规格数|sold_out_sizes:integer:库存为零规格数",
  lambda sku:(sum(sizes(sku).values()),sum(n>0 for n in sizes(sku).values()),sum(n==0 for n in sizes(sku).values())))
t("size_switch_impact","检查改码后的数量兑现","比较改码前后库存，判断拟购数量能否保持；更换尺码需重新报价。","从 40 换成 42 码，还能买同样数量吗？","sku size target_size quantity",
  "old_stock:integer:原码库存|new_stock:integer:新码库存或零|fulfillable:boolean:新码能否满足数量",
  lambda sku,size,target_size,quantity:(stock(sku,size),sizes(sku).get(target_size,0),sizes(sku).get(target_size,0)>=quantity))
t("size_price_floor","找某尺码最低购入成本","在品类内汇总目标尺码有货的候选，取最低单价及其 SKU。","40 码鞋至少多少钱能买到？","category size",
  "options:array:最低价且所选码有货的 sku、price_fen",lambda category,size:lowest_size(category,size))
t("size_matrix","列多个 SKU 的尺码比较矩阵","按款和用户点名的多个尺码生成库存矩阵，未提供的码标记 unsupported。","这几双的 40 和 42 码放在一张表看。","skus requested_sizes",
  "rows:array:每行 sku 与 inventory（尺码到数量或 unsupported）",lambda skus,requested_sizes:[dict(sku=k,inventory={s:sizes(k).get(s,"unsupported") for s in requested_sizes}) for k in dict.fromkeys(skus)])
t("selection_revision","识别购鞋选择是否已变","比较旧款旧码与当前 SKU 尺码，列明变动字段，原批准不可套用。","刚才从健步鞋换成轻跑鞋了，原选择改了哪项？","old_sku old_size sku size",
  "changed_fields:array:发生变化的 sku、size",lambda old_sku,old_size,sku,size:[k for k,changed in (("sku",item(old_sku).sku!=item(sku).sku),("size",old_size!=size)) if changed],source=COMMERCE+"resolve")


def lowest_size(category,size):
    options=[i for i in products(category) if sizes(i.sku).get(size,0)>0]
    best=min((i.price_fen for i in options),default=None)
    return [dict(sku=i.sku,price_fen=i.price_fen) for i in options if i.price_fen==best]


def nearest(sku,n):
    options=[int(s) for s,v in sizes(sku).items() if s.isdigit() and v]
    distance=min((abs(s-n) for s in options),default=None)
    return [dict(size=str(s),distance=distance) for s in options if abs(s-n)==distance]


def size_runs(sku):
    blocks=[]
    for n in sorted(int(s) for s,v in sizes(sku).items() if s.isdigit() and v):
        if blocks and blocks[-1]["last"]==n-1:
            blocks[-1]["last"]=n
        else:
            blocks.append(dict(first=n,last=n))
    return blocks


C.stage(COMMERCE+"_shipping_window","比较 delivery_window 的 start_at、end_at 与用户要求；选中 sku 和 size 后交 shop.quote_request。",
        "普通实物默认按最早配送日估算。指定送达日属于礼物计划的安排，真实购买仍以原场景重报的承诺为准。")
t("standard_delivery_window","查询标准配送承诺","按 SKU 备货日、商户配送时段或即时电子交付生成起止时刻。","现在买这双鞋，预计什么时候送到？","sku as_of",
  "delivery_window:object:含 start_at 最早及 end_at 最晚时刻",delivery)
t("arrival_by_occasion","测试纪念日之前能否收货","比较这件商品的最晚送达时刻与生日或纪念日的截止。","周日生日聚会前能送到吗？","sku as_of deliver_by",
  "on_time:boolean:最晚送达是否早于或等于截止|margin_minutes:integer:截止与最晚送达间隔，可负",
  lambda sku,as_of,deliver_by:(dt(delivery(sku,as_of)["end_at"])<=dt(deliver_by),minutes(deliver_by,delivery(sku,as_of)["end_at"])))
t("planned_delivery_date","推算计划送礼实际日期","考虑 SKU 最短提前天数，计划目标过早时推至最早可达日期；电子卡按付款当日处理。","希望礼物这天送，现在买最早是哪天？","sku wanted_date as_of",
  "delivery_date:string:实际用于计划的当地日期|shift_days:integer:相对目标日期偏移，提前则为负",
  lambda sku,wanted_date,as_of:planned(sku,wanted_date,as_of),source=SHOPS+"earliest")
t("latest_order_day","反推实物采购最晚日期","从希望收货日减去备货天数，为日历添加最后询价日期。","周二想送到，哪天最晚得下单？","sku wanted_date",
  "order_by_date:string:最晚询价的当地日期|lead_days:integer:目录备货天数",
  lambda sku,wanted_date:((read_date(wanted_date)-timedelta(days=item(sku).lead_days)).isoformat(),item(sku).lead_days),
  handoff="将 order_by_date 交日历或计划页面生成提醒；当天仍要重新查询 SKU 与报价。")
t("lead_filter","按采购提前期筛货","仅显示不超过指定备货天数的同品类选项。","鞋服里哪些是次日达的？","category lead_days",
  "items:array:各商品卡及 lead_days",lambda category,lead_days:[{**card(i),"lead_days":i.lead_days} for i in products(category) if i.lead_days<=lead_days])
t("deadline_shortlist","按到货截止和预算联合筛选","仅保留含费价在预算内且最晚可按时收到的同品类商品。","预算 350 元，明天傍晚前要收到，有哪些鞋？","category max_fen as_of deliver_by",
  "items:array:商品卡与最晚 end_at",lambda category,max_fen,as_of,deliver_by:[{**card(i),"end_at":delivery(i.sku,as_of)["end_at"]} for i in products(category) if i.price_fen<=max_fen and dt(delivery(i.sku,as_of)["end_at"])<=dt(deliver_by)])
t("instant_filter","区分实体配送和即时交付","把所选 SKU 分为电子即时交付与物流配送两组。","哪些礼物可以马上到账，哪些得等快递？","skus",
  "instant:array:电子即时交付 SKU|physical:array:实体配送 SKU",
  lambda skus:([s for s in skus if shop(s).slot==shops.INSTANT],[s for s in skus if shop(s).slot!=shops.INSTANT]),source=SHOPS+"SHOPS")
t("ship_slot_label","显示商户原始履约承诺","按商户回传目录中配送渠道及原始时段文字，供解释配送方式。","这个商家用什么物流，写的是几点前送？","merchant_ref",
  "label:string:平台与商户显示名|slot:string:原始送达时段或即时交付说明",lambda merchant_ref:(merchant(merchant_ref).label,merchant(merchant_ref).slot),source=SHOPS+"SHOPS")
t("consolidated_arrival","核算多件全部到齐时刻","从每件最晚送达中取最大值，并指出决定齐货时间的 SKU。","我买的几样都到齐要等到什么时候？","skus as_of",
  "all_by:string:最晚到齐时刻|blocking_skus:array:决定该时刻的 SKU",lambda skus,as_of:arrival_summary(skus,as_of))
t("delivery_overlap","检查多包裹配送窗有无交集","对多件取最晚开始与最早结束，以便安排一次集中收货。","我能不能安排一个时段一起收这些件？","skus as_of",
  "windows:array:重叠时至多一项 start_at、end_at；不重叠为空",lambda skus,as_of:overlap(skus,as_of))
t("delivery_calendar","按到货日归并采购清单","将各商品按预计到货日分组，生成分日收货清单。","帮我按日期整理哪天会收到什么。","skus as_of",
  "days:object:当地日期对应预计当日送达的 SKU 列表",lambda skus,as_of:group_skus(skus,lambda s:delivery(s,as_of)["end_at"][:10]))
t("delivery_spread","衡量一次采购的分批到货跨度","计算采购清单第一件和最后一件最晚送达时刻相隔多少小时。","这些包裹分几天到，首尾相隔多久？","skus as_of",
  "span_minutes:integer:首末包裹承诺送达时刻间隔分钟",lambda skus,as_of:minutes(max(delivery(s,as_of)["end_at"] for s in skus),min(delivery(s,as_of)["end_at"] for s in skus)))
t("delivery_cost_tradeoff","比较快递时效和同款预算取舍","比较两款商品的价格变化与承诺到达提前量。","换成另一款能早到多久，要多花多少钱？","sku other_sku as_of",
  "extra_fen:integer:第二款减第一款目录价|minutes_saved:integer:第二款相较第一款提前分钟（晚到为负）",
  lambda sku,other_sku,as_of:(price(other_sku)-price(sku),minutes(delivery(sku,as_of)["end_at"],delivery(other_sku,as_of)["end_at"])))
t("reception_duration","计算可安排收件的时段长度","按商家时段算出收件窗口宽度，区分即时电子交付。","这个快递的上门时间窗有多宽？","sku as_of",
  "minutes:integer:配送时段长度|instant:boolean:是否电子即时交付",lambda sku,as_of:(minutes(delivery(sku,as_of)["end_at"],delivery(sku,as_of)["start_at"]),shop(sku).slot==shops.INSTANT))
t("gift_plan_quote","为指定日期准备礼物计划报价","按对象、品类、目标日和预算调用原目录计划报价函数；只给目录报价供计划页参考。","妈妈生日当天想送花，预算之内排个计划。",
  "category for_whom wanted_date as_of gift_budget_fen","quotes:array:至多一个 sku、quote_id、delivery_date、price_fen；无候选为空",
  lambda category,for_whom,wanted_date,as_of,gift_budget_fen:gift_quote(category,for_whom,wanted_date,as_of,gift_budget_fen),source=SHOPS+"quote",
  handoff="将 sku、delivery_date 交采购计划；quote_id 属目录计划，实际商城付款需 /api/scene/shop/quotes 单独核价。")
t("priority_by_lead","按备货期排序购买提醒","结合共同目标日期，优先列出需要最早开始采购的 SKU。","想同一天送给家人，哪些东西要先买？","skus wanted_date",
  "schedule:array:按最晚询价日升序的 sku、order_by",lambda skus,wanted_date:sorted([dict(sku=s,order_by=(read_date(wanted_date)-timedelta(days=item(s).lead_days)).isoformat()) for s in dict.fromkeys(skus)],key=lambda r:r["order_by"]))


def planned(sku,wanted,at):
    target=read_date(wanted)
    day=dt(at).date() if shop(sku).slot==shops.INSTANT else shops.earliest(item(sku),target,dt(at))
    return day.isoformat(),(day-target).days


def arrival_summary(skus,at):
    times={s:delivery(s,at)["end_at"] for s in skus}
    latest=max(times.values())
    return latest,[s for s,v in times.items() if v==latest]


def overlap(skus,at):
    spans=[delivery(s,at) for s in skus]
    start=max(w["start_at"] for w in spans)
    end=min(w["end_at"] for w in spans)
    return [dict(start_at=start,end_at=end)] if start<=end else []


def gift_quote(category,who,wanted,at,budget):
    actual=shop(products(category)[0].sku).category
    target=dt(at).date() if actual=="giftcard" else read_date(wanted)
    q=shops.quote(actual,for_whom=who,delivery_date=target,at=dt(at),budget_fen=budget)
    return [dict(sku=q.item.sku,quote_id=q.quote_id,delivery_date=q.delivery_date.isoformat(),price_fen=q.item.price_fen)] if q else []


C.stage(COMMERCE+"shop_quote","将选择传 POST /api/scene/shop/quotes；取得真实 quote_ref、版本后，核对资金来源再去银行确认。",
        "样例报价和目录报价不能用于付款。库存、尺码、档案或报价变动时重新选择并走原场景核价。")
t("quote_request","准备选定 SKU 重新核价","将 sku、size、quantity 及同一商品的地址许可引用组装为原核价接口的请求。","选 S303、40 码一双，可以重新核价了。","sku size quantity address_ref grant_ref",
  "body:object:sku、size、quantity、address_ref、grant_ref",lambda sku,size,quantity,address_ref,grant_ref:quote_request(sku,size,quantity,address_ref,grant_ref))
t("quote_identifier_lookup","还原目录报价来源","用原 lookup_quote 解码目录报价号，找出真实商户、SKU、报价与送达日。","这张旧的目录报价当时对应什么商品？","quote_id",
  "quote:object:sku、merchant_ref、quoted_at、delivery_date、price_fen",lambda quote_id:lookup(quote_id),source=SHOPS+"lookup_quote")
t("catalog_quote_age","核对旧目录报价成色","目录报价号内含原时刻与日期；比较保存时刻和两小时有效期，标注当时能否引用。","收藏的礼物报价过期多久了？","quote_id as_of",
  "age_minutes:integer:观察时刻距报价分钟数|expired:boolean:是否达到两小时|valid_until:string:原目录失效时刻",lambda quote_id,as_of:quote_age(quote_id,as_of),source=SHOPS+"QUOTE_TTL")
t("item_query","准备商城公开候选检索","将品类别名、预算与偏好映射到 GET /api/scene/shop/items 查询参数。","先只看价格内的步行鞋，不给商家地址。","category max_fen preference",
  "query:object:category、max_fen、preference",lambda category,max_fen,preference:dict(category=shop(products(category)[0].sku).category,max_fen=max_fen,preference=preference),
  source=COMMERCE+"shop_options",handoff="把 query 传 GET /api/scene/shop/items；结果的 sku、sizes[].size 进入重新核价。")
t("order_line","组装购买确认卡明细行","以目录字段组成 SKU、尺码、单价、件数和总价的只读核对行。","去确认前让我核对一次款号、尺码和单价。","sku size quantity",
  "line:object:sku、size、name、quantity、unit_fen、total_fen",lambda sku,size,quantity:line(sku,size,quantity))
t("address_change","检查更换地址后授权失效范围","区分本次配送引用是否与旧报价地址相同；换地址提示重新取得对应许可。","我想换送到另一个地址，还能用刚才的许可吗？","sku address_ref new_address_ref",
  "new_scope_required:boolean:更换地址需重授|context_ref:string:本次 SKU|subject_ref:string:本次地址档案引用",
  lambda sku,address_ref,new_address_ref:(address_ref!=new_address_ref,item(sku).sku,new_address_ref),source=COMMERCE+"_delivery_grant")
t("stored_value_flag","识别可转赠电子购物卡","结合商品所属类别和即时发放属性标示储值类商品，交银行策略处理。","这个礼品卡会按普通实物单提示我吗？","sku",
  "stored_value:boolean:是否属于电子礼品卡|instant:boolean:是否即时发放",lambda sku:(shop(sku).category=="giftcard",shop(sku).slot==shops.INSTANT),
  source=BANK+"policy_context",handoff="将 sku、merchant_ref 和正式报价交银行，风险定级和核身以原流程为准。")
t("merchant_risk_facts","提取商户核身判断事实","给出合作商户和即时商品两项事实，供解释银行重估原因。","为什么换到这家店后确认要求可能不同？","sku",
  "merchant_ref:string:商品商户|whitelisted:boolean:合作商户标记|instant:boolean:即时发放标记",
  lambda sku:(shop(sku).id,shop(sku).whitelisted,shop(sku).slot==shops.INSTANT),source=BANK+"policy_context")
t("cumulative_outflow_check","测算本日购物后累计支出","用用户给定的已发生金额与银行策略提供的阈值做试算。","加上今天已经花的，这单是否会超过我给的累计线？","sku quantity paid_today_fen daily_limit_fen",
  "projected_fen:integer:加入本单后的累计额|over_limit:boolean:累计额严格超过所给阈值",
  lambda sku,quantity,paid_today_fen,daily_limit_fen:(paid_today_fen+price(sku)*quantity,paid_today_fen+price(sku)*quantity>daily_limit_fen),source=BANK+"policy_context")
t("order_budget_cap","求多件购物的最高可接受单价","按免运费场景的件数，从单笔上限反推每件可接受的最高价。","预算 350 元，买两件时单件最多多少钱？","max_fen quantity",
  "unit_cap_fen:integer:整分单价上限|unused_fen:integer:整除后未分配尾差",
  lambda max_fen,quantity:divmod(max_fen,quantity),source=COMMERCE+"_shop_facts")
t("ordered_inventory_key","核对所选库存锁对象","生成 SKU 与规格专用库存键和该规格的初始快照数量，只用于对照。","这张确认卡会核对哪个码的库存？","sku size",
  "inventory_key:string:shop:SKU:尺码|initial_units:integer:本地夹具初始库存",
  lambda sku,size:(f"shop:{sku}:{size}",stock(sku,size)),source=COMMERCE+"_stock_key")
t("shopping_pot_fit","初筛网购心愿罐用途","按银行该域的用途关键词识别可能适用的心愿罐，最终核对状态、期限和可用额仍由资金来源接口完成。","名字叫购鞋的罐子能列作候选吗？","pot_purpose",
  "purpose_matches:boolean:罐名称命中生活、日常、心愿、网购、购物、采购或鞋",
  lambda pot_purpose:any(w in pot_purpose for w in ("生活","日常","心愿","网购","购物","采购","鞋")),source=BANK+"_sources")


def quote_request(sku,size,quantity,address_ref,grant_ref):
    if stock(sku,size)<quantity:
        raise ValueError("所选尺码库存不足，请重新选择")
    return dict(sku=sku,size=size,quantity=quantity,address_ref=address_ref,grant_ref=grant_ref)


def lookup(quote_id):
    q=shops.lookup_quote(quote_id)
    if not q:
        raise ValueError("目录报价号无效，请重新获取计划报价")
    return dict(sku=q.item.sku,merchant_ref=q.shop.id,quoted_at=iso(q.quoted_at.replace(tzinfo=ZONE)),delivery_date=q.delivery_date.isoformat(),price_fen=q.item.price_fen)


def quote_age(quote_id,at):
    q=lookup(quote_id)
    ends=iso(dt(q["quoted_at"])+shops.QUOTE_TTL)
    return minutes(at,q["quoted_at"]),dt(at)>=dt(ends),ends


def line(sku,size,quantity):
    stock(sku,size)
    return dict(sku=sku,size=size,name=item(sku).name,quantity=quantity,unit_fen=price(sku),total_fen=price(sku)*quantity)


C.stage(COMMERCE+"_fulfillment","以 order_id 到 GET /api/scene/orders/{order_id} 取原单实际回执；时间表用于解释对应的模拟物流阶段。",
        "没有原单时只展示排程。过时事件或已签收单不重复触发银行操作。")
t("shipping_steps","生成商城物流节点","依据商户交付方式生成接单、待发货、发货、签收的模拟时间表。","这件实物从接单到签收会经过哪些节点？","sku as_of",
  "steps:array:按顺序的 state、at",steps)
t("parcel_stage_at","推演某时刻包裹状态","读取观察时刻已到期的最后物流节点，电子卡在付款时进入交付。","如果明早八点刷新，这件应该到哪一步？","sku as_of observed_at",
  "provider_state:string:观察时刻的最近履约阶段",lambda sku,as_of,observed_at:parcel_state(sku,as_of,observed_at))
t("milestone_time","定位指定物流节点时刻","根据现有商品排程检索指定节点；电子卡无快递单时返回空。","让我看看这款预计几点发货。","sku as_of desired_state",
  "matches:array:最多一条 state 与 at；商品无此节点则为空",lambda sku,as_of,desired_state:[r for r in steps(sku,as_of) if r["state"]==desired_state])
t("next_shipping_update","查未到的下一物流里程碑","从观察时刻向后找第一条未发生的状态变化；已签收时为空。","接下来我应该什么时候再来查物流？","sku as_of observed_at",
  "next:array:最多一个预计变化 state 与 at",lambda sku,as_of,observed_at:[r for r in steps(sku,as_of) if dt(r["at"])>dt(observed_at)][:1])
t("merchant_dispatch_workload","聚合各店待发包裹","对每个 SKU 的预计阶段做快照，逐店统计尚未从商家发出的件数。","我这些单里，还有哪些店没发货？","skus as_of observed_at",
  "pending:object:商户编号到未发货件数",lambda skus,as_of,observed_at:dict(Counter(item(s).shop_id for s in skus if parcel_state(s,as_of,observed_at) in ("accepted","pending_shipment"))))
t("physical_receipt_schedule","计划需本人收货的实物","剔除即时电子交付，按最晚时刻列出实体收货安排。","哪些包裹需要安排人收，按顺序列下。","skus as_of",
  "deliveries:array:实物 sku、merchant_ref、start_at、end_at",
  lambda skus,as_of:sorted([dict(sku=s,merchant_ref=item(s).shop_id,**delivery(s,as_of)) for s in skus if shop(s).slot!=shops.INSTANT],key=lambda r:r["end_at"]))
t("delivery_notice_dedup","生成可重复投递的物流事件标识","按项目的状态序列与版本构造配送通知的去重标识。","怎么判断这两条签收通知是不是同一个节点？","order_id sku as_of desired_state",
  "events:array:匹配节点的 provider_order_ref、event_id、version",lambda order_id,sku,as_of,desired_state:[dict(provider_order_ref="shop:"+order_id,event_id=f"shop:{order_id}:{r['state']}:{v}",version=v) for v,r in enumerate(steps(sku,as_of),1) if r["state"]==desired_state and v>1],source=COMMERCE+"_deliver_fulfillment_event")


def parcel_state(sku,at,now):
    occurred=[r for r in steps(sku,at) if dt(r["at"])<=dt(now)]
    return occurred[-1]["state"] if occurred else "not_started"


C.stage(COMMERCE+"_shop_return_eligible","将 order_id、reason 交原单 cancel-quote；售后报价交 shop.refund_proposal；退款、回执与原付款来源由原场景核对。",
        "按原单商户、实际签收日和条款重新检查。状态不符或超过时限时展示原因和原单记录。")
t("return_terms","查看商户退货条款原文","读取所选 SKU 所属商户的取消、退货及运费原始条款。","这双鞋签收后能退吗，运费谁付？","sku",
  "merchant_ref:string:签约商户编号|terms:string:该商户目录所载原文",lambda sku:(shop(sku).id,shop(sku).refund),source=SHOPS+"SHOPS")
t("return_postage","识别退货运费声明","检查商户条款是否明确由买家自理退货运费，未写明则提示查原单。","这双板鞋退回去的快递费是我出吗？","sku",
  "cost_policy:string:buyer_pays 或 check_original_terms|terms:string:商户原始条款",lambda sku:("buyer_pays" if "运费自理" in shop(sku).refund else "check_original_terms",shop(sku).refund),source=SHOPS+"SHOPS")
t("perishable_cancel_deadline","倒推鲜花蛋糕免费取消截止","分别按原配送窗起始前 12 或 24 小时计算免费取消截止；其他品类无此规则。","这束花最晚要提前多久取消？","sku as_of",
  "cutoffs:array:适用时含 hours_before、cancel_before；其他品类为空",lambda sku,as_of:custom_cutoff(sku,as_of))
t("signed_return_window","计算签收后售后窗口","用实际签收时间推算生鲜 24 小时或普通商品 7 天截止，鲜花蛋糕适用配送前规则。","签收后我的最后售后时刻是什么时候？","sku delivered_at",
  "windows:array:若适用含 hours、ends_at；定制商品为空",lambda sku,delivered_at:return_window(sku,delivered_at))
t("return_window_remaining","测算签收后剩余售后时间","核对当前时刻是否已签收、是否在商户售后窗口内以及还剩多久。","现在退已经签收的商品还来得及吗？","sku delivered_at observed_at",
  "result:object:state 为 before_delivery、in_window、expired 或 use_delivery_cutoff；适用时含 remaining_minutes",lambda sku,delivered_at,observed_at:return_clock(sku,delivered_at,observed_at))
t("in_transit_cancellation","检查运输中是否可取消","按原规则，生鲜超市支持发货后取消，其他普通商品须等待签收再查退货。","包裹已经发出了，现在还能撤单吗？","sku",
  "may_cancel_in_transit:boolean:该店是否支持运输中取消|next_step:string:query_original 或 wait_for_delivery",
  lambda sku:(shop(sku).id=="GR01","query_original" if shop(sku).id=="GR01" else "wait_for_delivery"))
t("activation_clause","核对数码激活限制","读取原文中的激活限制并按用户选择的激活状态给出条款提示。","这台数码商品已经激活，条款上有什么要注意？","sku activated",
  "clause_applies:boolean:原文含激活限制|manual_review:boolean:商品已激活且该限制适用",
  lambda sku,activated:("激活后不支持" in shop(sku).refund,activated and "激活后不支持" in shop(sku).refund),source=SHOPS+"SHOPS")
t("giftcard_binding_clause","核对电子卡绑定条件","按所属品类、是否已绑定解释商户的未绑定退款条款。","如果电子购物卡已经绑定，还能按未绑定退吗？","sku bound",
  "is_giftcard:boolean:是否为礼品卡|binding_blocks:boolean:绑定状态是否阻碍该条款",lambda sku,bound:(shop(sku).category=="giftcard",bound and shop(sku).category=="giftcard"),source=SHOPS+"SHOPS")
t("aftersale_kind","判断取消或签收退货类型","根据原单阶段与商户类型，区分取消询价、签收退货询价及查单等待。","我这笔要申请撤单，还是申请签收退货？","sku provider_state",
  "kind:string:cancel_quote、return_quote 或 check_order",lambda sku,provider_state:aftersale_kind(sku,provider_state))
t("return_eligibility","按原单条件预判售后入口","同时校验银行已付、可退额、商户与阶段，按实际配送窗、签收时间对照规则。","请把我这单能不能申请售后的原因逐项核对。","sku bank_state provider_state paid_fen refunded_fen reserved_fen delivery_start delivered_at observed_at",
  "reasons:array:阻碍售后的中文原因；空列表可去原单询价",lambda **x:eligibility(**x),source=COMMERCE+"_aftersale_facts")
t("return_stock_effect","说明售后对库存的预期影响","取消尚未发出的原单时按原数量恢复库存，已发出或签收后不做该种恢复。","撤单后库存会立刻加回去吗？","sku quantity provider_state",
  "inventory_units_if_accepted:integer:售后若获受理，该次取消恢复的单位数",lambda sku,quantity,provider_state:quantity if item(sku) and provider_state in ("accepted","pending_shipment") else 0,source=COMMERCE+"execute")
t("refund_reconcile_state","读退货与到账的分别进度","按商户退货受理与实际银行退款状态列出应查询的回执。","退货已受理，钱是不是已经到账？","after_state bank_state",
  "merchant_status:string:机构状态|credited:boolean:银行是否已标记 refunded|next_step:string:check_bank_receipt、track_return 或 read_original",
  lambda after_state,bank_state:(after_state,bank_state=="refunded","check_bank_receipt" if bank_state=="refunded" else ("track_return" if after_state in ("return_accepted","returned","cancelled") else "read_original")),source=COMMERCE+"reconcile")
t("return_quote_basis","准备售后条款核对清单","将原单号、SKU 对应商户和实际签收时点整理为售后核对依据。","申请退货之前我需要准备哪些原单信息？","order_id sku delivered_at",
  "basis:object:parent_order_id、sku、merchant_ref、delivered_at、terms",lambda order_id,sku,delivered_at:dict(parent_order_id=order_id,sku=sku,merchant_ref=shop(sku).id,delivered_at=iso(dt(delivered_at)),terms=shop(sku).refund))


def custom_cutoff(sku,at):
    h={"FL01":12,"CK01":24}.get(shop(sku).id)
    return [dict(hours_before=h,cancel_before=shift(delivery(sku,at)["start_at"],-h*60))] if h else []


def return_window(sku,delivered):
    m=shop(sku).id
    if m in ("FL01","CK01"):
        return []
    h=24 if m=="GR01" else 168
    return [dict(hours=h,ends_at=shift(delivered,h*60))]


def return_clock(sku,delivered,at):
    windows=return_window(sku,delivered)
    if not windows:
        return dict(state="use_delivery_cutoff")
    if dt(at)<dt(delivered):
        return dict(state="before_delivery")
    active=dt(at)<=dt(windows[0]["ends_at"])
    return dict(state="in_window" if active else "expired",remaining_minutes=max(0,minutes(windows[0]["ends_at"],at)))


def aftersale_kind(sku,state):
    m=shop(sku).id
    if state in ("accepted","pending_shipment") or (m=="GR01" and state=="shipped"):
        return "cancel_quote"
    if state=="delivered" and m not in ("CK01","FL01"):
        return "return_quote"
    return "check_order"


def eligibility(sku,bank_state,provider_state,paid_fen,refunded_fen,reserved_fen,delivery_start,delivered_at,observed_at):
    reasons=[]
    if bank_state!="paid":
        reasons.append("银行原单未处于已付状态")
    if paid_fen<=refunded_fen+reserved_fen:
        reasons.append("原单可退额不足")
    m=shop(sku).id
    if aftersale_kind(sku,provider_state)=="check_order":
        reasons.append("当前履约阶段不支持售后")
    elif m in ("FL01","CK01"):
        h=12 if m=="FL01" else 24
        if dt(observed_at)>=dt(delivery_start)-timedelta(hours=h):
            reasons.append("已过免费取消截止")
    elif provider_state=="delivered" and return_clock(sku,delivered_at,observed_at)["state"]!="in_window":
        reasons.append("观察时刻不在有效签收售后窗口")
    return reasons


C.stage(SHOPS+"catalog","将选中的 sku 列入购物清单并逐项选规格，再由原商城核价与银行确认。",
        "目录未覆盖的品类需重新选择；预算达不到最低组合金额时向用户显示缺口。")
t("minimum_category_basket","求跨品类最低采购预算","每个指定品类选一件最低价实物或电子商品，求满足品类清单的最低总额。","鞋和书各买一件，最低要准备多少？","categories gift_budget_fen",
  "items:array:每个请求品类选中的 sku、price_fen、category|minimum_fen:integer:所选最低总额|missing_fen:integer:距离预算的缺口",
  lambda categories,gift_budget_fen:minimum_basket(categories,gift_budget_fen))
t("giftcard_denominations","读取电子购物卡可选面额","仅列目录中的礼品卡 SKU，区分在给定预算内能选择的面额与偏高面额。","我只要一张电子购物卡，预算能选哪个面额？","max_fen",
  "choices:array:各礼品卡 sku、face_fen、within_budget",lambda max_fen:[dict(sku=i.sku,face_fen=i.price_fen,within_budget=i.price_fen<=max_fen) for i in products("giftcard")])


def minimum_basket(categories,budget):
    chosen={}
    for category in categories:
        i=min(products(category),key=lambda p:(p.price_fen,p.sku))
        k=shop(i.sku).category
        chosen[k]=dict(category=k,sku=i.sku,price_fen=i.price_fen)
    total=sum(r["price_fen"] for r in chosen.values())
    return list(chosen.values()),total,max(0,total-budget)


TOOLS=C.tools
