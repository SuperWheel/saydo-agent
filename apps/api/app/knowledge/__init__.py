"""知识库（WS9，F-GN-14）：产品说明、规则 FAQ、商户取消指引，以及纯 Python 的关键词检索。

一句话定位：知识库回答「规则是什么」，工具回答「你的账户是什么」（技术文档 §5.9）。
余额、交易、持仓、额度、测评等级只来自工具；产品的风险等级和可售状态只取产品主数据，知识库文本不参与任何判断。

- 规则 FAQ、监管法规要点、商户取消指引是 kb/ 下的 YAML（随代码版本化，入库前双人审核）；产品说明由产品主数据
  core_mock/wealth.PRODUCTS 生成，保证和申购赎回时用的数字一致。
- 每条标明知识类别（kind）：「监管 / 法规通用知识」引用法律和监管文件原文要点，出处带文件名、条款、文号、发布机构、施行日期；
  「本行（演示）业务规则」是比赛原型参数，和代码里的实际参数一致，两者冲突时以代码为准；商户取消路径是团队整理的「一般路径」，未向商户核实。
- 加载时扫描注入特征（security.inspect），命中的条目不入库，记在 REJECTED 里。
- 检索：中文按字的二元组切分，英文和数字按词，BM25 打分；最佳条目的分数和查询词覆盖率都过门槛（或覆盖率很高）才算「查到」，
  否则返回空结果，由上层如实说没查到，不让模型用常识补充。
- 可选的向量通道（embedding.py）：配了 EMBEDDING_PROVIDER 时，BM25 和余弦相似度按 RRF 混合排序，「查到」要同时过
  BM25 门槛和向量相似度下限（或覆盖率过宽松门槛、相似度很高）；没配置、向量没就绪、超时或出错时和纯 BM25 一字不差。
- 可选的重排模型（rerank.py）：配了 RERANK_PROVIDER 时，把 BM25 和向量名次融合的前 10 条（没向量时 BM25 前 10）送去重排，
  按重排分数排序，「查到」改由最高重排分数决定；没配置、超时或出错时回到上面的路径，结果一字不差。
"""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

import yaml

from ..core_mock.wealth import ORIGINAL_PRODUCTS, PRODUCTS, PRODUCT_CODES, PRODUCT_MENTION, RISK_LABEL, Product, pct
from ..security import inspect
from . import embedding, rerank

KB_DIR = Path(__file__).parent / "kb"
SOURCE_PREFIX = "演示知识库"
DISCLAIMER = "演示知识库内容（规则为比赛原型参数，产品为虚构产品），仅供参考，以本行正式公告为准"
KIND_REGULATION = "监管 / 法规通用知识"
KIND_BANK = "本行（演示）业务规则"
PRODUCT_LIBRARY = {"library": "product", "name": "理财产品说明（虚构产品）", "kind": KIND_BANK,
                   "version": "kb-2026-10", "effective": "2026-10-01"}

# 「查到」的门槛，用 evals/kb.yaml 校准（站内问题最低约 11 分，超范围问题最高约 8 分）；知识库扩充后要重新跑 scripts/kb_eval.py 校准
MIN_SCORE = 10.0  # 最佳条目的 BM25 分数
MIN_COVERAGE = 0.15  # 查询词（IDF 加权）被最佳条目覆盖的比例；扩库到 100 条后从 0.12 调到 0.15（评测集里命中题最低约 0.18，超范围题最高约 0.12）
SURE_COVERAGE = 0.6  # 短而准的问法（「R2 是什么意思」）分数低但几乎全被覆盖，覆盖率过这个数也算查到；超范围问题最高约 0.3
RELATIVE_CUTOFF = 0.6  # 第二、三条命中的分数至少是第一条的这个比例，否则不带上

# 混合检索（只在配了向量通道时生效）。按硅基流动 Qwen3-Embedding-8B（1024 维，查询带检索指令）在 evals/kb.yaml 上校准：
# 命中题最相近条目的相似度最低 0.686、中位 0.835；超范围题 11 / 12 在 0.34–0.49，「信用卡分期提额到十万」0.769（覆盖率 0.115）。
# 另试的换说法问题：「房贷提前还款要违约金吗」（超范围，BM25 误命中）0.58，「信用卡额度能提到二十万吗」（超范围）0.776，
# 「买了稳盈30天中途急用钱能拿出来吗」（应命中，覆盖率 0.115）0.841。换向量模型后要重新跑 scripts/kb_eval.py（每题打印相似度）再调
SIM_FLOOR = 0.6  # BM25 判为查到时，最相近条目的余弦相似度还要过这个下限：挡掉 0.58 那类字面误命中，离命中题最低的 0.686 还有余量
SIM_SURE = 0.82  # BM25 没过门槛、但覆盖率过 LOOSE_COVERAGE 且相似度过这个数，也算查到；要高于超范围题的 0.769 / 0.776
LOOSE_COVERAGE = 0.1  # 低于 MIN_COVERAGE；超范围题有几道在 0.10–0.17，所以还要靠很高的相似度一起把关
SIM_MARGIN = 0.05  # 向量侧候选：相似度和第一名相差不超过这个数
RRF_K = 60  # 倒数排名融合：1 / (RRF_K + BM25 名次) + 1 / (RRF_K + 向量名次)
DOC_SUMMARY = 200  # 条目向量用标题 + 问法 + 正文前这么多字
# 重排（可选）：「查到」门槛是最高重排分数过 RERANK_MIN_SCORE（按模型预设，见 config.RERANK_MIN_SCORES）
RERANK_POOL = 10  # 送去重排的候选条数；换说法难题集上前 10 条召回 152 / 153
RERANK_KEEP = 0.3  # 第二、三条的重排分数至少是第一条的这个比例：两套评测题里真正相关的次条有 29 / 33 在这之上，0.002 这类无关条目不带


@dataclass(frozen=True)
class Entry:
    id: str
    library: str  # faq / product / merchant_cancel
    library_name: str  # 子库名，如「常见问题」
    title: str  # 条款标题
    body: str  # 条文
    version: str
    effective: str  # 生效日期
    q: tuple[str, ...] = ()  # 用户可能的问法，只参与检索
    merchant: str | None = None  # 商户取消指引：对应的登记商户规范名
    where: str = ""
    steps: tuple[str, ...] = ()
    tips: tuple[str, ...] = ()
    kind: str = KIND_BANK  # 知识类别：监管 / 法规通用知识，或本行（演示）业务规则
    basis: tuple[str, ...] = ()  # 依据，如「《存款保险条例》第五条（国务院令第660号，国务院，2015-05-01 施行）」
    urls: tuple[str, ...] = ()  # 依据的官方原文链接，只上卡片（链接里的长数字串发给模型会被当成卡号打码）

    @property
    def source(self) -> str:
        """出处：知识库 · 类别 · 子库 · 条款 · 依据（文件 · 条款 · 文号 · 机构 · 施行日期）· 版本 · 生效日期。"""
        basis = f" · 依据：{'；'.join(self.basis)}" if self.basis else ""
        return f"{SOURCE_PREFIX} · {self.kind} · {self.library_name} · {self.title}{basis} · {self.version} · {self.effective} 生效"

    def view(self) -> dict:
        return {"id": self.id, "title": self.title, "text": self.body, "source": self.source}


@dataclass
class SearchResult:
    hits: list[tuple[Entry, float]] = field(default_factory=list)
    coverage: float = 0.0  # 最佳条目对查询词的覆盖率（0–1）
    mode: str = "bm25"  # bm25 / hybrid（这一问用上了向量）/ rerank（用上了重排模型）
    similarity: float | None = None  # 混合模式下最相近条目的余弦相似度
    fallback: str = ""  # 配了向量通道但这一问没用上的原因（timeout / 异常类名），写审计用
    rerank_score: float | None = None  # 重排模式下最高的重排分数（0–1）
    rerank_fallback: str = ""  # 配了重排但这一问没用上的原因，写审计用

    @property
    def entries(self) -> list[Entry]:
        return [e for e, _ in self.hits]


# ---------- 数据加载 ----------

def _yuan(fen: int) -> str:
    return f"{fen // 100:,}" if fen % 100 == 0 else f"{fen / 100:,.2f}"


def _product_entries(products: list[Product]) -> list[Entry]:
    """每个产品两条：产品概要、赎回规则和费用。数字全部来自产品主数据。"""
    lib = PRODUCT_LIBRARY
    out = []
    for code, name, kind, risk, term, settle, min_fen, bench, buy_bp, redeem_bp, redeem_days, _m, aliases, intro, status in products:
        if not aliases:
            aliases = (name.removesuffix("（虚构）"), code)  # 检索可按全名或代码，不添加产品简称
        term_text = (f"封闭期 {term} 天，封闭期内不能提前赎回，到期自动赎回到活期" if term
                     else "开放式净值型，交易日可以随时申购、赎回")
        if status == "closed":
            term_text = "暂停销售；" + (term_text if term else "开放式净值型，可申请赎回")
        bench_text = f"业绩比较基准 {pct(bench[0])}–{pct(bench[1])}（不代表实际收益）" if bench else "没有业绩比较基准，收益随净值变化"
        overview = (f"{name}是{kind}产品，风险等级 {RISK_LABEL[risk]}；{term_text}；起购金额 {_yuan(min_fen)} 元；{bench_text}。"
                    f"{intro}。本产品为虚构演示产品，不保本，过往业绩不代表未来表现。")
        arrive = "T+0（当天到账）" if settle == 0 else f"T+{settle}（提交赎回后第 {settle} 个交易日到账）"
        redeem = (f"封闭期 {term} 天内不能提前赎回，到期后自动赎回，资金 {arrive}" if term
                  else f"可以随时申请赎回，资金 {arrive}")
        buy_fee = f"申购费 {pct(buy_bp)}" if buy_bp else "不收申购费"
        redeem_fee = (f"持有不足 {redeem_days} 天赎回收取 {pct(redeem_bp)} 赎回费，持有满 {redeem_days} 天免赎回费"
                      if redeem_bp else "不收赎回费")
        out += [
            Entry(id=f"prod-{code.lower()}", library=lib["library"], library_name=lib["name"], title=f"{name}产品概要",
                  body=overview, version=lib["version"], effective=lib["effective"],
                  q=tuple(f"{a}{s}" for a in aliases for s in ("是什么产品", "风险高吗", "起购金额", "期限多长"))),
            Entry(id=f"prod-{code.lower()}-redeem", library=lib["library"], library_name=lib["name"],
                  title=f"{name}赎回规则和费用", body=f"{redeem}。{buy_fee}，{redeem_fee}。",
                  version=lib["version"], effective=lib["effective"],
                  q=tuple(f"{a}{s}" for a in aliases for s in ("能提前赎回吗", "赎回多久到账", "手续费", "赎回费"))),
        ]
    return out


def _merchant_body(where: str, steps: list[str], tips: list[str]) -> str:
    numbered = "；".join(f"{i}. {s}" for i, s in enumerate(steps, 1))
    body = f"一般路径（以{where}实际页面为准）：{numbered}。"
    return body + ("".join(f"{t}。" for t in tips))


def _basis(b: dict) -> str:
    extra = "，".join(x for x in (b.get("docno"), b["org"], f"{b['effective']} 施行") if x)
    return f"《{b['doc']}》{b['ref']}（{extra}）"


def _load_yaml(path: Path) -> list[Entry]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    lib, name, version, effective = doc["library"], doc["name"], doc["version"], str(doc["effective"])
    lib_kind = doc.get("kind", KIND_BANK)
    common = tuple(doc.get("common_tips") or ())
    out = []
    for e in doc["entries"]:
        if lib == "merchant_cancel":
            steps, tips = tuple(e["steps"]), tuple(e.get("tips") or ()) + (common if e.get("merchant") != "中国移动话费" else ())
            out.append(Entry(id=e["id"], library=lib, library_name=name, title=f"取消{e['name']}自动续费（一般路径）",
                             body=_merchant_body(e["where"], list(steps), list(tips)), version=version, effective=effective,
                             q=tuple(e.get("q") or ()), merchant=e.get("merchant"), where=e["where"], steps=steps, tips=tips,
                             kind=lib_kind))
        else:
            basis = e.get("basis") or []
            out.append(Entry(id=e["id"], library=lib, library_name=name, title=e["title"], body=e["body"].strip(),
                             version=version, effective=effective, q=tuple(e.get("q") or ()), kind=e.get("kind", lib_kind),
                             basis=tuple(_basis(b) for b in basis), urls=tuple(b["url"] for b in basis if b.get("url"))))
    return out


REJECTED: list[tuple[str, list[str]]] = []  # 入库扫描命中注入特征、没有入库的条目：(id, flags)


_ORIGINAL_CODES = tuple(p.code for p in ORIGINAL_PRODUCTS)
_GENERATED_CODES = {p.code for p in PRODUCTS}.difference(_ORIGINAL_CODES)


@lru_cache(maxsize=16)
def entries(product_codes: tuple[str, ...] | None = None) -> tuple[Entry, ...]:
    """全库校验时读取全部条款；在线查询只构建所需产品的条款。"""
    products = PRODUCTS if product_codes is None else [p for p in PRODUCTS if p.code in product_codes]
    rejected, out, seen = [], [], set()
    for e in [*_product_entries(products), *(x for p in sorted(KB_DIR.glob("*.yaml")) for x in _load_yaml(p))]:
        if e.id in seen:
            raise ValueError(f"知识库条目编号重复：{e.id}")
        seen.add(e.id)
        flags = inspect(" ".join((e.title, e.body, *e.q, *e.steps, *e.tips))).flags
        if flags:
            rejected.append((e.id, flags))
            continue
        out.append(e)
    if product_codes is None:
        REJECTED[:] = rejected
    else:
        REJECTED.extend(hit for hit in rejected if hit not in REJECTED)
    return tuple(out)


def merchant_entry(merchant: str) -> Entry | None:
    """登记商户规范名 → 商户取消指引条目。"""
    return next((e for e in entries(_ORIGINAL_CODES) if e.library == "merchant_cancel" and e.merchant == merchant), None)


# ---------- 切词 ----------

# 同义说法归一，查询和条文都做；长的写在前面
_SYNONYMS = [
    ("多长时间", "多久"), ("什么时候", "多久"), ("啥时候", "多久"), ("几天", "多久"), ("多少天", "多久"),
    ("同一家银行", "本行"), ("同一个银行", "本行"), ("马上到", "实时到账"), ("打错", "转错"),
    ("别的银行", "跨行"), ("其他银行", "跨行"), ("他行", "跨行"), ("外行", "跨行"),
    ("汇款", "转账"), ("转钱", "转账"), ("打钱", "转账"),
    ("要钱", "收费"), ("收钱", "收费"), ("费用", "收费"), ("免费", "收费"),
    ("丢了", "丢失"), ("掉了", "丢失"), ("不见了", "丢失"), ("找不到", "丢失"), ("弄丢", "丢失"),
    ("刷脸", "人脸"), ("提前取出", "提前赎回"), ("提前卖", "提前赎回"), ("取出来", "赎回"),
    ("b站", "哔哩哔哩"), ("苹果", "apple"), ("退订", "取消"), ("关掉", "关闭"), ("停掉", "停止"),
    ("一类", "i类"), ("二类", "ii类"), ("三类", "iii类"),
]
_WEAK = set("么吗呢吧啊嘛的了")  # 带这些字的二元组不算词（「么情」「费吗」「的卡」）
_STOP = set("的了吗呢吧啊么嘛是我你他她它们在和与或就都也还要能会可以怎什哪个这那有没不多少啥请问下一想把被给让得着过帮")
_TOKEN = re.compile(r"[一-鿿]+|[a-z0-9]+(?:\+[0-9]+)?")


def _normalize(text: str) -> str:
    t = unicodedata.normalize("NFKC", text).lower()
    for a, b in _SYNONYMS:
        t = t.replace(a, b)
    return t


def tokens(text: str) -> list[str]:
    out = []
    for run in _TOKEN.findall(_normalize(text)):
        if not ("一" <= run[0] <= "鿿"):
            out.append(run)
        elif len(run) == 1:
            if run not in _STOP:
                out.append(run)
        else:
            out += [b for b in (run[i:i + 2] for i in range(len(run) - 1))
                    if not (b[0] in _STOP and b[1] in _STOP) and not (_WEAK & set(b))]
    return out


# ---------- BM25 ----------

_K1, _B = 1.2, 0.75


@dataclass
class _Index:
    docs: list[Entry]
    tfs: list[Counter]
    lens: list[int]
    avg: float
    df: Counter

    def idf(self, t: str) -> float:
        n = len(self.docs)
        return math.log(1 + (n - self.df[t] + 0.5) / (self.df[t] + 0.5))


def _doc_tokens(e: Entry) -> list[str]:
    # 标题和问法各算两遍：用户的问法和它们最接近
    return tokens(e.title) * 2 + [t for q in e.q for t in tokens(q)] * 2 + tokens(e.body)


@lru_cache(maxsize=16)
def _index(product_codes: tuple[str, ...] = ()) -> _Index:
    # 通用问答维持原有词频与向量库大小。点名某款新产品时，只加入所问产品的说明，避免相似系列串款。
    docs = list(entries(product_codes or _ORIGINAL_CODES))
    tfs = [Counter(_doc_tokens(e)) for e in docs]
    lens = [sum(tf.values()) for tf in tfs]
    df = Counter(t for tf in tfs for t in tf)
    return _Index(docs, tfs, lens, sum(lens) / max(len(lens), 1), df)


def _doc_text(e: Entry) -> str:
    return f"{e.title}。{'；'.join(e.q)}。{e.body[:DOC_SUMMARY]}"


@lru_cache
def doc_texts() -> tuple[str, ...]:
    """送去算条目向量的文本，和 _index().docs 一一对应。"""
    return tuple(_doc_text(e) for e in _index().docs)


def warm_embeddings(block: bool = False) -> bool:
    """配了向量通道时预先算好条目向量（启动时后台跑；评测脚本 block=True）。返回是否已就绪。"""
    return embedding.enabled() and embedding.doc_vectors(doc_texts(), block=block) is not None


def search(query: str, top_k: int = 3) -> SearchResult:
    """返回命中的条目（按分数从高到低，最多 top_k 条）。没过「查到」门槛时 hits 为空。"""
    mentioned = dict.fromkeys(PRODUCT_CODES.get(m, m.upper()) for m in PRODUCT_MENTION.findall(query))
    targeted = any(code in _GENERATED_CODES for code in mentioned)
    idx = _index(tuple(mentioned)[:4]) if targeted else _index()
    q = list(dict.fromkeys(tokens(query)))
    if not q or not idx.docs:
        return SearchResult()
    scores = []
    for i, tf in enumerate(idx.tfs):
        s = 0.0
        for t in q:
            if f := tf.get(t):
                s += idx.idf(t) * f * (_K1 + 1) / (f + _K1 * (1 - _B + _B * idx.lens[i] / idx.avg))
        scores.append(s)
    order = sorted(range(len(scores)), key=lambda i: -scores[i])
    best = order[0]
    reranking = not targeted and rerank.enabled()
    if scores[best] <= 0 and not reranking:  # 配了重排时关键词一个没对上也继续：向量候选还可能查到
        return SearchResult()
    total = sum(idx.idf(t) for t in q)
    coverage = round(sum(idx.idf(t) for t in q if t in idx.tfs[best]) / total, 3) if scores[best] > 0 else 0.0
    lexical_ok = scores[best] > 0 and (
        (scores[best] >= MIN_SCORE and coverage >= MIN_COVERAGE) or coverage >= SURE_COVERAGE)

    fallback, sims = "", None
    if not targeted and embedding.enabled() and (vecs := embedding.doc_vectors(doc_texts())) is not None:
        qv, fallback = embedding.query_vector(query)
        if qv is not None:
            sims = [embedding.cosine(qv, v) for v in vecs]
    rerank_fallback = ""
    if reranking:
        found, rerank_fallback = _reranked(idx, query, scores, order, sims, coverage, top_k)
        if found is not None:
            found.fallback = fallback
            return found
    # 没配重排，或这一问重排没用上：下面和不配重排时一字不差
    if scores[best] <= 0:
        return SearchResult(fallback=fallback, rerank_fallback=rerank_fallback)
    if sims is not None:
        found = _hybrid(idx, scores, order, coverage, lexical_ok, sims, top_k)
        found.rerank_fallback = rerank_fallback
        return found
    if not lexical_ok:
        return SearchResult(coverage=coverage, fallback=fallback, rerank_fallback=rerank_fallback)
    hits = [(idx.docs[i], round(scores[i], 3)) for i in order[:top_k] if scores[i] >= scores[best] * RELATIVE_CUTOFF]
    return SearchResult(hits=hits, coverage=coverage, fallback=fallback, rerank_fallback=rerank_fallback)


def _reranked(idx: _Index, query: str, scores: list[float], order: list[int], sims: list[float] | None,
              coverage: float, top_k: int) -> tuple[SearchResult | None, str]:
    """重排：(结果, 没用上的原因)。结果为 None 表示这一问重排没用上（超时、出错、冷却中），由调用方走原来的路径。
    候选：有向量时取 BM25 名次和向量名次 RRF 融合的前 RERANK_POOL 条，没有时取 BM25 前 RERANK_POOL 条（得分 > 0）。
    BM25 得 0 分的条目不算 BM25 名次：它们之间的先后只是条目顺序，不能把向量排在前面的条目挤出候选。"""
    if sims is not None:
        brank = {i: r for r, i in enumerate(order, 1)}
        vrank = {i: r for r, i in enumerate(sorted(range(len(sims)), key=lambda i: -sims[i]), 1)}
        fused = {i: (1 / (RRF_K + brank[i]) if scores[i] > 0 else 0.0) + 1 / (RRF_K + vrank[i]) for i in vrank}
        cands = sorted(fused, key=lambda i: -fused[i])[:RERANK_POOL]
    else:
        cands = [i for i in order[:RERANK_POOL] if scores[i] > 0]
    if not cands:
        return None, ""
    texts = doc_texts()
    rs, reason = rerank.scores(query, [texts[i] for i in cands])
    if rs is None:
        return None, reason
    ranked = sorted(range(len(cands)), key=lambda j: -rs[j])
    top = rs[ranked[0]]
    found = SearchResult(coverage=coverage, mode="rerank", rerank_score=round(top, 4),
                         similarity=round(max(sims), 4) if sims is not None else None)
    if top < rerank.min_score():
        return found, ""
    found.hits = [(idx.docs[cands[j]], round(rs[j], 4)) for j in ranked[:top_k] if rs[j] >= top * RERANK_KEEP]
    return found, ""


def _hybrid(idx: _Index, scores: list[float], order: list[int], coverage: float, lexical_ok: bool,
            sims: list[float], top_k: int) -> SearchResult:
    """BM25 名次和向量名次做倒数排名融合；门槛由 BM25 覆盖率和向量相似度共同决定。"""
    vorder = sorted(range(len(sims)), key=lambda i: -sims[i])
    top_sim = round(sims[vorder[0]], 4)
    ok = (lexical_ok and top_sim >= SIM_FLOOR) or (coverage >= LOOSE_COVERAGE and top_sim >= SIM_SURE)
    if not ok:
        return SearchResult(coverage=coverage, mode="hybrid", similarity=top_sim)
    brank = {i: r for r, i in enumerate(order, 1)}
    vrank = {i: r for r, i in enumerate(vorder, 1)}
    best = scores[order[0]]
    cands = {i for i in order[:top_k * 2] if scores[i] > 0 and scores[i] >= best * RELATIVE_CUTOFF}
    cands |= {i for i in vorder[:top_k * 2] if sims[i] >= top_sim - SIM_MARGIN}
    fused = {i: 1 / (RRF_K + brank[i]) + 1 / (RRF_K + vrank[i]) for i in cands}
    ranked = sorted(cands, key=lambda i: -fused[i])[:top_k]
    return SearchResult(hits=[(idx.docs[i], round(fused[i], 5)) for i in ranked], coverage=coverage,
                        mode="hybrid", similarity=top_sim)
