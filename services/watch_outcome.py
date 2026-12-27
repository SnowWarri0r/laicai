"""盯盘员提醒的事后走势: 记下每条提醒那一刻的价格, 收盘后补 30 分钟后、当天收盘、下一交易日收盘、5 个交易日后的价格,
按检测器统计提醒之后的涨跌分布, 用来看每个检测器提醒之后通常发生了什么、噪音大不大。只做事后记录, 不据此给方向。

对象: 带 A 股代码的提醒看那只股票; 全市场提醒(MARKET_DETECTORS)看大盘。
大盘 = 上证A指与深证综指各自相对起点的涨跌取平均(TDX 不提供中证全指), 个股同时记同时点的大盘, 用来算相对大盘。
起点: 交易日 9:30~15:00 记下的提醒取当时那一分钟的价格(盘中); 9:30 前记下的取上一交易日收盘, 15:00 后或非交易日取最近一个收盘。
价格来自 TDX(1 分钟线与日线, 日线未复权, 除权日前后的个股涨跌会失真)。
"""
from __future__ import annotations

from datetime import datetime

SKIP_DETECTORS = {"fresh_buy", "scheduled", "fund_drop", "fund_est_miss", "books_drift"}
MARKET_DETECTORS = {"market_ebb", "etf_burst", "style"}
MKT = "MKT"
SUB_LABELS = {"tail_pull": "尾盘拉升", "sealed_close": "收盘封板", "fund_drop": "基金跌幅", "fund_est_miss": "基金估值偏差"}
BENCH = ("sh000002", "sz399106")
HORIZONS = (("30", "30 分钟后"), ("close", "当天收盘"), ("d1", "下一交易日收盘"), ("d5", "5 个交易日后"))
GIVE_UP_DAYS = 10          # 起点后这么多个交易日还补不齐就不再试
LOOKBACK = 40              # 只补最近这么多个交易日的提醒


def target_of(f: dict) -> str | None:
    det, code = f.get("detector"), str(f.get("code") or "")
    if det in SKIP_DETECTORS:
        return None
    if code and code.isdigit() and len(code) == 6:
        return code
    if det in MARKET_DETECTORS:
        return MKT
    return None


def anchor_of(created_at: str, date: str, days: list[str]) -> tuple[str, str] | None:
    """(起点交易日, 盘中时刻 HH:MM 或 '')。days = 升序交易日。"""
    try:
        dt = datetime.fromisoformat(created_at)
        d, hm = dt.strftime("%Y-%m-%d"), dt.strftime("%H:%M")
    except (TypeError, ValueError):
        d, hm = date, "15:00"
    if d in days and "09:30" <= hm < "15:00":
        return d, hm
    if d in days and hm < "09:30":
        before = [x for x in days if x < d]
    else:
        before = [x for x in days if x <= d]
    return (before[-1], "") if before else None


def at_minute(points: list[dict], hm: str, after: int = 0) -> float | None:
    """1 分钟线里 hm 那一分钟(没有就取之前最近一分钟; 早于第一根取第一根)往后数 after 根的价格。"""
    if not points:
        return None
    i = 0
    for j, p in enumerate(points):
        if str(p.get("time") or "") <= hm:
            i = j
    k = i + after
    return points[k]["price"] if k < len(points) else None


def ratio(a, b) -> float | None:
    return round((a / b - 1) * 100, 2) if a and b else None


class _Data:
    """一次补齐过程里的行情缓存。"""

    def __init__(self, today: str):
        self.today = today
        self._day: dict[str, dict[str, float]] = {}
        self._min: dict[tuple[str, str], list] = {}

    async def closes(self, code: str) -> dict[str, float]:
        from services import tdx_client as tdx
        if code not in self._day:
            k = await tdx.kline(code, "day", 120)
            self._day[code] = {b["date"][:10]: b["close"] for b in (k or {}).get("bars") or []}
        return self._day[code]

    async def minutes(self, code: str, day: str) -> list:
        from services import tdx_client as tdx
        if (code, day) not in self._min:
            m = await tdx.minute(code, "" if day == self.today else day)
            self._min[(code, day)] = (m or {}).get("points") or []
        return self._min[(code, day)]

    async def trading_days(self) -> list[str]:
        return sorted(await self.closes(BENCH[0]))


async def _prices(data: _Data, code: str, day: str, hm: str, days: list[str], after_close: bool) -> dict:
    """单个代码从起点起各时点的价格; 取不到的为 None。"""
    closes = await data.closes(code)
    out = {"p0": None, "p30": None, "p_close": None, "p_d1": None, "p_d5": None}
    i = days.index(day)
    if hm:
        pts = await data.minutes(code, day)
        out["p0"] = at_minute(pts, hm)
        out["p30"] = at_minute(pts, hm, 30) if after_close or day < data.today else None
        out["p_close"] = closes.get(day) if (after_close or day < data.today) else None
    else:
        out["p0"] = closes.get(day)
    for key, n in (("p_d1", 1), ("p_d5", 5)):
        if i + n < len(days) and (days[i + n] < data.today or after_close):
            out[key] = closes.get(days[i + n])
    return out


async def _bench(data: _Data, day: str, hm: str, days: list[str], after_close: bool) -> dict:
    """大盘各时点 = 两个指数各自相对起点的比值取平均, 起点为 1。"""
    parts = [await _prices(data, c, day, hm, days, after_close) for c in BENCH]
    out = {}
    for k in ("p0", "p30", "p_close", "p_d1", "p_d5"):
        vs = [p[k] / p["p0"] for p in parts if p[k] and p["p0"]]
        out["b" + k[1:]] = round(sum(vs) / len(vs), 6) if len(vs) == len(parts) else None
    return out


def _complete(row: dict) -> bool:
    keys = ["p0", "p_d1", "p_d5"] + (["p30", "p_close"] if row["anchor_time"] else [])
    return all(row.get(k) is not None for k in keys)


async def fill(now: datetime | None = None) -> dict:
    """补齐最近 LOOKBACK 个交易日里还没补完的提醒。返回 {added, updated, pending}。"""
    from database import get_db
    from services.watcher import now_cst
    now = now or now_cst()
    today = now.strftime("%Y-%m-%d")
    after_close = now.strftime("%H:%M") >= "15:05"
    data = _Data(today)
    days = await data.trading_days()
    if not days:
        raise RuntimeError("TDX 日线取不到, 交易日历无从判断")
    since = days[-LOOKBACK] if len(days) >= LOOKBACK else days[0]
    db = await get_db()
    try:
        cur = await db.execute(
            "SELECT f.id, f.detector, f.code, f.date, f.created_at, o.finding_id AS has, o.anchor_day, o.anchor_time "
            "FROM watch_finding f LEFT JOIN watch_outcome o ON o.finding_id = f.id "
            "WHERE f.date >= ? AND (o.done IS NULL OR o.done = 0) ORDER BY f.id", (since,))
        rows = [dict(r) for r in await cur.fetchall()]
        added = updated = pending = 0
        for r in rows:
            tgt = target_of(r)
            if not tgt:
                continue
            anc = (r["anchor_day"], r["anchor_time"] or "") if r["has"] else anchor_of(r["created_at"], r["date"], days)
            if not anc or anc[0] not in days:
                continue
            day, hm = anc
            b = await _bench(data, day, hm, days, after_close)
            if tgt == MKT:
                p = {"p" + k[1:]: v for k, v in b.items()}
            else:
                p = await _prices(data, tgt, day, hm, days, after_close)
            row = {"anchor_time": hm, **p, **b}
            done = _complete(row) or (len(days) - 1 - days.index(day)) > GIVE_UP_DAYS
            await db.execute(
                "INSERT INTO watch_outcome (finding_id, target, anchor_day, anchor_time, p0, p30, p_close, p_d1, p_d5, "
                "b0, b30, b_close, b_d1, b_d5, done, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?) "
                "ON CONFLICT(finding_id) DO UPDATE SET p0=excluded.p0, p30=excluded.p30, p_close=excluded.p_close, "
                "p_d1=excluded.p_d1, p_d5=excluded.p_d5, b0=excluded.b0, b30=excluded.b30, b_close=excluded.b_close, "
                "b_d1=excluded.b_d1, b_d5=excluded.b_d5, done=excluded.done, updated_at=excluded.updated_at",
                (r["id"], tgt, day, hm, p["p0"], p["p30"], p["p_close"], p["p_d1"], p["p_d5"],
                 b["b0"], b["b30"], b["b_close"], b["b_d1"], b["b_d5"], int(done), now.isoformat(timespec="seconds")))
            if r["has"]:
                updated += 1
            else:
                added += 1
            pending += 0 if done else 1
        await db.commit()
    finally:
        await db.close()
    return {"added": added, "updated": updated, "pending": pending}


def returns(o: dict) -> dict:
    """一条记录 → 各时点涨跌(%) 与相对大盘(个股)。"""
    out = {}
    for h, _ in HORIZONS:
        r = ratio(o.get("p_" + h if h != "30" else "p30"), o.get("p0"))
        if r is None:
            continue
        b = ratio(o.get("b_" + h if h != "30" else "b30"), o.get("b0"))
        out[h] = {"ret": r} | ({"excess": round(r - b, 2)} if b is not None and o.get("target") != MKT else {})
    return out


async def for_findings(ids: list[int]) -> dict[int, dict]:
    from database import get_db
    if not ids:
        return {}
    db = await get_db()
    try:
        cur = await db.execute(f"SELECT * FROM watch_outcome WHERE finding_id IN ({','.join('?' * len(ids))})", ids)
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    return {r["finding_id"]: {"target": r["target"], "anchor_day": r["anchor_day"], "anchor_time": r["anchor_time"],
                              "returns": returns(r)} for r in rows}


def _agg(xs: list[float]) -> dict:
    s = sorted(xs)
    n = len(s)
    return {"n": n, "mean": round(sum(s) / n, 2), "median": round(s[n // 2] if n % 2 else (s[n // 2 - 1] + s[n // 2]) / 2, 2),
            "up": round(sum(1 for x in s if x > 0) / n * 100)}


async def stats() -> dict:
    """按检测器汇总: 各时点涨跌的均值 / 中位数 / 上涨占比; 个股另给相对大盘的均值。同一只股票同一天的同类提醒只算一次。
    另给同一段时间里所有交易日的大盘基准(下一交易日、5 个交易日), 方便对照「提醒之后」与「随便哪天之后」。"""
    from database import get_db
    from services.watcher import SCHEDULE
    labels = {d: lab for d, lab, *_ in SCHEDULE} | SUB_LABELS
    db = await get_db()
    try:
        cur = await db.execute("SELECT o.*, f.detector FROM watch_outcome o JOIN watch_finding f ON f.id = o.finding_id")
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    by: dict[str, dict[str, dict[str, list]]] = {}
    first = min((r["anchor_day"] for r in rows), default=None)
    seen = set()
    for r in sorted(rows, key=lambda r: r["finding_id"]):
        k = (r["detector"], r["target"], r["anchor_day"]) if r["target"] != MKT else (r["detector"], r["finding_id"])
        if k in seen:
            continue                     # 同一检测器同一只股票同一天的多条提醒(如几份公告)只算一次
        seen.add(k)
        d = by.setdefault(r["detector"], {})
        for h, v in returns(r).items():
            d.setdefault(h, {"ret": [], "excess": []})
            d[h]["ret"].append(v["ret"])
            if "excess" in v:
                d[h]["excess"].append(v["excess"])
    out = []
    for det, hs in by.items():
        item = {"detector": det, "label": labels.get(det, det), "market": det in MARKET_DETECTORS, "horizons": {}}
        for h, v in hs.items():
            if v["ret"]:
                item["horizons"][h] = _agg(v["ret"]) | ({"excess_mean": round(sum(v["excess"]) / len(v["excess"]), 2)} if v["excess"] else {})
        item["n"] = max((x["n"] for x in item["horizons"].values()), default=0)
        out.append(item)
    out.sort(key=lambda x: -x["n"])
    return {"detectors": out, "since": first, "baseline": await _baseline(first) if first else {},
            "horizons": [{"key": k, "label": lab} for k, lab in HORIZONS]}


async def _baseline(since: str) -> dict:
    """since 起每个交易日收盘之后, 大盘下一交易日与 5 个交易日的涨跌分布。"""
    data = _Data(datetime.now().strftime("%Y-%m-%d"))
    series = [await data.closes(c) for c in BENCH]
    days = sorted(set(series[0]) & set(series[1]))
    out = {}
    for h, n in (("d1", 1), ("d5", 5)):
        xs = []
        for i, d in enumerate(days):
            if d >= since and i + n < len(days):
                xs.append(round(sum((s[days[i + n]] / s[d] - 1) * 100 for s in series) / len(series), 2))
        if xs:
            out[h] = _agg(xs)
    return out
