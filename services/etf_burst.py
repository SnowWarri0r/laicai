"""宽基 ETF 盘中爆量: 几只沪深 300 / 中证 500 / 中证 1000 ETF 的 5 分钟成交额合计, 与前 10 个交易日同一时段均值相比。

标定(2018~2026-10 逐笔聚合成 5 分钟): 合计 ≥ 同时段均值 8 倍的交易日, 2024 年起平均每月约 1.3 天, 多出现在大盘急跌 /
政策消息 / 大资金集中进出的时段。研究里该格之后的涨跌方向分不出来, 所以这里只陈述「这一段成交异常放大」这个事实。
排除 09:35(含开盘集合竞价)与 15:00(含收盘集合竞价)两根; 基准至少要有 MIN_BASE 天的同时段数据。
"""
from __future__ import annotations

ETFS = {"510300": "沪深300ETF华泰柏瑞", "510310": "沪深300ETF易方达", "510330": "沪深300ETF华夏",
        "510500": "中证500ETF南方", "512100": "中证1000ETF南方"}
RATIO = 8.0
BASE_DAYS, MIN_BASE = 10, 8
SKIP_TIMES = ("09:35", "15:00")
BARS = 800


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


def bursts(grid: dict[str, dict[str, dict]], day: str, ratio: float = RATIO) -> list[dict]:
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


def episodes(hits: list[dict]) -> list[dict]:
    """相邻(间隔 5 分钟)的爆量时段并成一段, 每段取倍数最大的那根为代表, 附起止时刻。"""
    def mins(hm):
        h, m = map(int, hm.split(":"))
        return h * 60 + m
    groups: list[list[dict]] = []
    for h in hits:
        gap = mins(h["time"]) - mins(groups[-1][-1]["time"]) if groups else None
        if groups and (gap == 5 or (groups[-1][-1]["time"] == "11:30" and h["time"] == "13:05")):
            groups[-1].append(h)
        else:
            groups.append([h])
    return [{**max(g, key=lambda x: x["ratio"]), "start": g[0]["time"], "end": g[-1]["time"], "bars": len(g)} for g in groups]


async def today_bursts(day: str) -> dict | None:
    """拉几只 ETF 的 5 分钟线, 返回 {day, has_today, episodes}; TDX 拿不到返回 None。"""
    import services.tdx_client as tdx
    raw = {}
    for c in ETFS:
        k = await tdx.kline(c, "minute5", BARS)
        if (k or {}).get("bars"):
            raw[c] = k["bars"]
    if not raw:
        return None
    grid = slots(raw)
    return {"day": day, "has_today": day in grid, "episodes": episodes(bursts(grid, day))}
