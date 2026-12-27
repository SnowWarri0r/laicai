"""宽基 ETF 盘中爆量: 按指数分组, 每组几只 ETF 的 5 分钟成交额合计, 与前 10 个交易日同一时段均值相比。

分组看是因为资金常常只进其中一两个指数, 混在一起加总会被冲淡。各组平时的波动差很多, 门槛分开定:
按 2024-12 ~ 2026-12 的 5 分钟线标定, 每组 2026 年平均每月约 2~3 天达到。放量那一刻指数涨跌都有(约各三分之一,
科创 50 偏向上涨), 所以同时给出这一段的方向; 之后怎么走不下结论, 只陈述「这一段成交异常放大」。
排除 09:35(含开盘集合竞价)与 15:00(含收盘集合竞价)两根; 基准至少要有 MIN_BASE 天的同时段数据。
"""
from __future__ import annotations

import asyncio

GROUPS = {   # 指数: (倍数门槛, {代码: 名称}); 第一只用来看这段的涨跌
    "上证50": (8.0, {"510050": "上证50ETF华夏"}),
    "沪深300": (8.0, {"510300": "沪深300ETF华泰柏瑞", "510310": "沪深300ETF易方达", "510330": "沪深300ETF华夏", "159919": "沪深300ETF嘉实"}),
    "中证A500": (3.0, {"512050": "A500ETF华夏", "159352": "A500ETF南方", "159338": "A500ETF国泰", "563360": "A500ETF华泰柏瑞"}),
    "中证500": (10.0, {"510500": "中证500ETF南方", "159922": "中证500ETF嘉实"}),
    "中证1000": (7.0, {"512100": "中证1000ETF南方", "159845": "中证1000ETF华夏"}),
    "科创50": (5.0, {"588000": "科创50ETF华夏", "588080": "科创50ETF易方达", "588060": "科创50ETF广发"}),
}
ETFS = {c: n for _r, m in GROUPS.values() for c, n in m.items()}
BASE_DAYS, MIN_BASE = 10, 8
SKIP_TIMES = ("09:35", "15:00")
BARS, LIVE_BARS = 800, 60          # 每天第一次拉全, 之后每分钟只拉当天这一截
FLAT = 0.001                       # 一段涨跌在 ±0.1% 以内算没动

_raw: dict = {"day": "", "bars": {}}
_tail: dict = {"day": "", "rows": []}


def slots(bars_by_code: dict[str, list[dict]]) -> dict[str, dict[str, dict]]:
    """{代码: 5 分钟 bars} → {日期: {时刻: {amount 合计, by 各只成交额}}}; 只收各只都有的格不强求, 缺的按 0。"""
    out: dict[str, dict[str, dict]] = {}
    for code, bars in bars_by_code.items():
        for b in bars:
            day, hm = b["date"][:10], b["date"][11:16]
            if hm in SKIP_TIMES or not b.get("amount"):
                continue
            s = out.setdefault(day, {}).setdefault(hm, {"amount": 0.0, "by": {}})
            s["amount"] += b["amount"]
            s["by"][code] = b["amount"]
    return out


def bursts(grid: dict[str, dict[str, dict]], day: str, ratio: float) -> list[dict]:
    """day 当天每个时段对比前 BASE_DAYS 个交易日同时段均值, 返回倍数 ≥ ratio 的时段(时间升序)。"""
    prev = sorted(d for d in grid if d < day)[-BASE_DAYS:]
    out = []
    for hm, s in sorted((grid.get(day) or {}).items()):
        base = [grid[d][hm]["amount"] for d in prev if hm in grid[d]]
        if len(base) < MIN_BASE:
            continue
        avg = sum(base) / len(base)
        if avg > 0 and s["amount"] / avg >= ratio:
            out.append({"time": hm, "amount": s["amount"], "base": avg, "ratio": s["amount"] / avg, "by": s["by"]})
    return out


def _mins(hm: str) -> int:
    h, m = map(int, hm.split(":"))
    return h * 60 + m


def _next_to(a: str, b: str) -> bool:
    return 0 <= _mins(b) - _mins(a) <= 5 or (a == "11:30" and b == "13:05")


def episodes(hits: list[dict]) -> list[dict]:
    """相邻(间隔 5 分钟)的爆量时段并成一段, 每段取倍数最大的那根为代表, 附起止时刻。"""
    groups: list[list[dict]] = []
    for h in hits:
        if groups and _next_to(groups[-1][-1]["time"], h["time"]):
            groups[-1].append(h)
        else:
            groups.append([h])
    return [{**max(g, key=lambda x: x["ratio"]), "start": g[0]["time"], "end": g[-1]["time"], "bars": len(g)} for g in groups]


def move(bars: list[dict], day: str, start: str, end: str) -> float | None:
    """这一段(start 那根的开盘 → end 那根的收盘)的涨跌幅。"""
    seg = [b for b in bars if b["date"][:10] == day and start <= b["date"][11:16] <= end]
    return seg[-1]["close"] / seg[0]["open"] - 1 if seg and seg[0].get("open") else None


def direction(chg: float | None) -> str:
    return "" if chg is None else "拉升" if chg > FLAT else "下跌" if chg < -FLAT else "没动"


def scan(raw: dict[str, list[dict]], day: str) -> dict:
    """{groups: [{index, ratio 当天最大倍数, line 门槛, time, amount, chg}], episodes: 跨指数合并后的各段}。"""
    groups, eps = [], []
    for name, (line, members) in GROUPS.items():
        bars = {c: raw[c] for c in members if raw.get(c)}
        if not bars:
            continue
        lead = raw.get(next(iter(members))) or next(iter(bars.values()))
        allr = bursts(slots(bars), day, 0.0)
        if not allr:
            continue
        top = max(allr, key=lambda x: x["ratio"])
        groups.append({"index": name, "ratio": round(top["ratio"], 2), "line": line, "time": top["time"], "amount": top["amount"],
                       "chg": move(lead, day, top["time"], top["time"]), "now": round(allr[-1]["ratio"], 2), "now_time": allr[-1]["time"]})
        for e in episodes([h for h in allr if h["ratio"] >= line]):
            eps.append({**e, "index": name, "line": line, "chg": move(lead, day, e["start"], e["end"])})
    merged: list[dict] = []
    for e in sorted(eps, key=lambda x: (x["start"], x["end"])):
        if merged and (e["start"] <= merged[-1]["end"] or _next_to(merged[-1]["end"], e["start"])):
            merged[-1]["parts"].append(e)
            merged[-1]["end"] = max(merged[-1]["end"], e["end"])
        else:
            merged.append({"start": e["start"], "end": e["end"], "parts": [e]})
    return {"groups": groups, "episodes": merged}


def auction_share(bars: list[dict], day: str) -> dict | None:
    """14:57 之后(收盘集合竞价)成交额占全天的比重, 与前 BASE_DAYS 日均值。bars = 1 分钟线; 当天没收盘返回 None。"""
    tot: dict[str, float] = {}
    auc: dict[str, float] = {}
    for b in bars:
        d, m = b["date"][:10], b["date"][11:16]
        tot[d] = tot.get(d, 0.0) + b["amount"]
        if m > "14:57":
            auc[d] = auc.get(d, 0.0) + b["amount"]
    prev = [auc[d] / tot[d] for d in sorted(tot) if d < day and auc.get(d) and tot[d]][-BASE_DAYS:]
    if not auc.get(day) or not tot.get(day) or len(prev) < MIN_BASE:
        return None
    return {"share": round(auc[day] / tot[day], 4), "avg": round(sum(prev) / len(prev), 4), "amount": auc[day]}


def parse_premium(text: str) -> dict[str, float]:
    """腾讯行情文本 → {代码: 现价相对参考净值的溢价}(第 78 项 = 参考净值)。收盘后取到的就是收盘溢价。"""
    out = {}
    for line in text.split(";"):
        f = line.split('"', 1)[-1].split("~")
        try:
            if len(f) > 78 and float(f[78]) > 0:
                out[f[2]] = round(float(f[3]) / float(f[78]) - 1, 5)
        except ValueError:
            continue
    return out


def _premium_sync(codes: list[str]) -> dict[str, float]:
    from services.popularity import _UA, _session
    r = _session().get("https://qt.gtimg.cn/q=" + ",".join(("sh" if c[0] == "5" else "sz") + c for c in codes),
                       headers={"User-Agent": _UA, "Referer": "https://gu.qq.com/"}, timeout=8)
    return parse_premium(r.content.decode("gbk", "replace"))


async def closing(day: str) -> list[dict]:
    """收盘后: 每个指数第一只 ETF 的收盘竞价占比与收盘溢价 [{index, share, avg, amount, premium}]; 当天算过就用缓存。"""
    import services.tdx_client as tdx
    if _tail["day"] == day:
        return _tail["rows"]
    lead = {name: next(iter(m)) for name, (_l, m) in GROUPS.items()}
    try:
        prem = await asyncio.to_thread(_premium_sync, list(lead.values()))
    except Exception:  # noqa: BLE001
        prem = {}
    rows = []
    for name, code in lead.items():
        a = auction_share(await tdx.minute1_all(code), day)
        if a:
            rows.append({"index": name, **a, "premium": prem.get(code)})
    if len(rows) == len(lead) and len(prem) == len(lead):
        _tail.update(day=day, rows=rows)
    return rows


async def load(day: str) -> dict[str, list[dict]]:
    """各只 ETF 的 5 分钟线。当天第一次拉全, 之后只拉最近一截并进去。TDX 拿不到的代码不在结果里。"""
    import services.tdx_client as tdx
    if _raw["day"] != day:
        _raw.update(day=day, bars={})
    sem = asyncio.Semaphore(4)

    async def one(code: str):
        old = _raw["bars"].get(code)
        async with sem:
            k = await tdx.kline(code, "minute5", LIVE_BARS if old else BARS)
        new = (k or {}).get("bars") or []
        if old and new:
            new = [b for b in old if b["date"] < new[0]["date"]] + new
        if new:
            _raw["bars"][code] = new
    await asyncio.gather(*(one(c) for c in ETFS))
    return _raw["bars"]


async def today_bursts(day: str) -> dict | None:
    """{day, has_today, groups, episodes}; TDX 拿不到返回 None。"""
    raw = await load(day)
    if not raw:
        return None
    has = any(b[-1]["date"][:10] >= day and any(x["date"][:10] == day for x in b[-LIVE_BARS:]) for b in raw.values())
    return {"day": day, "has_today": has, **scan(raw, day)}
