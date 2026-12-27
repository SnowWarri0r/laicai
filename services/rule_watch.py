"""规则监控: 把几类量价与市场结构规则做成常亮的灯, 只陈述现在处在什么状态, 不推断后市。

个股灯(持仓 / 观察池 / 交易计划里的票 / 人气榜前列), 每盏 {id, label, level, text, value, line, max}:
  heat    最近 20 日里涨得最多的 5 天, 平均每天涨多少
  bias    收盘价高出 10 日线多少
  runup   20 日涨幅
  redline 离严重异常波动的价格线还有多远(见 abnormal_move)
  fade    最近 5 天里高开 ≥2% 又收在开盘价下方的天数
  breakma 放量跌破 10 日线(量 ≥ 前 5 日均量 1.5 倍)
  vol     最近 5 日波动 ÷ 20 日波动, 且收在 10 日线下
  loss    持有的票: 现价低于持仓成本 ≥5%, 且走弱(收在 10 日线下, 或 5 日波动 > 20 日波动 1.5 倍)
  price   低价(接近 1 元面值退市线)
  spike   盘中孤立急拉: 一根 5 分钟线涨 ≥4.5% 没封板, 同行业其他票同期平均 <0.5%
  press   一直压在分时均价线下方、还在创当天新低(分钟)
level: off 正常 / near 接近 / on 达到。

市场灯: 宽基 ETF 爆量与尾盘占比(etf_burst)、大小盘与红利成长的 10 日强弱差、行业成交占比的历史分位、
股指期货升贴水、跌停家数、年末窗口、ETF 收盘竞价占比与溢价、盘后固定价格成交(after_hours)。全市场收盘扫描: 离严重异动线 ≤15% 的票, 以及「卡在线下」形态的票。
"""
from __future__ import annotations

import asyncio
import json
import statistics as st
import time

from database import get_db

HEAT = (0.06, 0.08)
BIAS = (0.10, 0.15)
RUNUP = (0.40, 0.60)
ROOM = (0.30, 0.15)
FADE_DAYS, FADE_OPEN, FADE = 5, 0.02, (2, 3)
BREAK_VOL = 1.5
VOL_RATIO = (1.25, 1.5)
PRICE = (3.0, 2.0)
LOSS = 0.05
SPIKE_UP, SPIKE_PEER = 0.045, 0.005
PRESS_MIN = (30, 120)
STUCK_RUN, STUCK_TOUCH, STUCK_TOUCHES, STUCK_STREAK = 0.60, 0.085, 2, 2
CROWD = 0.90
STYLE_W = 10
STYLE_FLIP = 0.01               # 两边差距不到 1% 时不算换边
PEERS = 12
HOT_N = 20
TTL = 60

STYLES = (   # id, 名称, 甲(代码, 名), 乙(代码, 名)
    ("size", "大小盘", ("sh000300", "大盘"), ("sz399303", "小盘")),
    ("value", "红利与成长", ("sh000015", "红利"), ("sz399006", "成长")),
)
FUTURES = (("IM0", "sh000852", "中证1000"), ("IC0", "sh000905", "中证500"))

_board: dict = {"at": 0.0, "data": None}
_lock = asyncio.Lock()
_industry: dict[str, list[str]] = {}


def _lv(v: float, near: float, on: float) -> str:
    """v 越大越靠近; near < on。反向的规则传负数。"""
    return "on" if v >= on else "near" if v >= near else "off"


def _light(id_: str, label: str, level: str, text: str, value=None, line=None, max_=None) -> dict:
    return {"id": id_, "label": label, "level": level, "text": text, "value": value, "line": line, "max": max_}


# ---------------- 个股 ----------------
def daily_lights(bars: list[dict]) -> list[dict]:
    """bars: 前复权日线升序 [{date, open, high, low, close, volume}], 最后一根可为盘中。不足 21 根返回 []。"""
    if len(bars) < 21:
        return []
    c = [b["close"] for b in bars]
    r = [c[i] / c[i - 1] - 1 for i in range(1, len(c))]
    out = []
    top5 = sum(sorted(r[-20:])[-5:]) / 5
    out.append(_light("heat", "近期猛涨", _lv(top5, *HEAT), f"最猛 5 天日均 {top5 * 100:+.1f}%", top5, HEAT[1], 0.12))
    ma10, pma10 = sum(c[-10:]) / 10, sum(c[-11:-1]) / 10
    bias = c[-1] / ma10 - 1
    out.append(_light("bias", "离 10 日线", _lv(bias, *BIAS), f"{bias * 100:+.1f}%", max(bias, 0), BIAS[1], 0.25))
    run = c[-1] / c[-21] - 1
    out.append(_light("runup", "20 日涨幅", _lv(run, *RUNUP), f"{run * 100:+.0f}%", max(run, 0), RUNUP[1], 1.0))
    fades = sum(1 for i in range(len(bars) - FADE_DAYS, len(bars))
                if bars[i]["open"] / c[i - 1] - 1 >= FADE_OPEN and c[i] < bars[i]["open"])
    out.append(_light("fade", "高开低走", _lv(fades, *FADE), f"5 天 {fades} 次", fades, FADE[1], FADE_DAYS))
    base = [b["volume"] or 0 for b in bars[-6:-1]]
    vr = (bars[-1]["volume"] or 0) / (sum(base) / 5) if sum(base) else 0
    broke = c[-1] < ma10 and c[-2] >= pma10
    out.append(_light("breakma", "破 10 日线", "on" if broke and vr >= BREAK_VOL else "near" if broke else "off",
                      f"今天跌破, 量是前 5 日 {vr:.1f} 倍" if broke else ("线下" if c[-1] < ma10 else "线上"), None))
    s5, s20 = st.stdev(r[-5:]), st.stdev(r[-20:])
    ratio = s5 / s20 if s20 else 0
    out.append(_light("vol", "波动放大", _lv(ratio, *VOL_RATIO) if c[-1] < ma10 else "off", f"{ratio:.1f} 倍", ratio, VOL_RATIO[1], 2.5))
    return out


def loss_light(bars: list[dict], cost: float | None) -> dict | None:
    """浮亏且走弱。浮亏不到 LOSS 或没走弱 = 正常 / 接近(只占一样且在浮亏)。没有成本(不是持仓)返回 None。"""
    if not cost or cost <= 0 or len(bars) < 21:
        return None
    c = [b["close"] for b in bars]
    r = [c[i] / c[i - 1] - 1 for i in range(1, len(c))]
    s20 = st.stdev(r[-20:])
    why = [t for t, ok in (("在 10 日线下", c[-1] < sum(c[-10:]) / 10), ("波动放大", s20 > 0 and st.stdev(r[-5:]) > VOL_RATIO[1] * s20)) if ok]
    pl = c[-1] / cost - 1
    lv = "off" if pl >= 0 else "on" if pl <= -LOSS and why else "near" if pl <= -LOSS or why else "off"
    return {**_light("loss", "浮亏走弱", lv, f"{pl * 100:+.1f}%", max(-pl, 0), LOSS, 0.3), "why": why}


def redline_light(ab: dict | None) -> dict | None:
    if not ab:
        return None
    room, hit = ab["today"]["room"], ab["today"]["triggered"]
    lv = "on" if hit else _lv(-room, -ROOM[0], -ROOM[1])
    return _light("redline", "异动红线", lv, "已触发" if hit else f"还差 {room * 100:.0f}%", max(0.0, 1 - max(room, 0)), 1 - ROOM[1], 1.0)


def price_light(name: str, price: float | None) -> dict | None:
    if not price:
        return None
    is_st = "ST" in (name or "").upper()
    lv = "on" if price < PRICE[1] or is_st else "near" if price < PRICE[0] else "off"
    return _light("price", "低价 / ST", lv, ("ST · " if is_st else "") + f"{price:g} 元", None)


def _clock(hm: str) -> int:
    return int(hm[:2]) * 60 + int(hm[3:5])


def five_min(pts: list[dict]) -> list[dict]:
    """分时点 → 5 分钟段 [{end 分钟数, close}], 与 5 分钟K 对齐(09:35、09:40…); 没走完的最后一段不收。"""
    last: dict[int, float] = {}
    for p in pts:
        if p.get("price"):
            m = _clock(p["time"])
            last[max(575, -(-m // 5) * 5)] = p["price"]
    end = _clock(pts[-1]["time"]) if pts else 0
    return [{"end": k, "close": v} for k, v in sorted(last.items()) if k <= end and k != 780]


def spikes(pts: list[dict], prev_close: float | None, lim_pct: float) -> list[dict]:
    """当天的急拉段: 一根 5 分钟涨 ≥ SPIKE_UP 且没封板(去掉开盘第一根与最后两根), 等下一根走完才算。
    [{start, end, confirm, up, back 下一根回吐占涨幅的比例}]"""
    b = five_min(pts)
    lim = prev_close * (1 + lim_pct / 100) - 0.011 if prev_close else float("inf")
    out = []
    for i in range(1, len(b) - 1):
        up = b[i]["close"] / b[i - 1]["close"] - 1
        if up >= SPIKE_UP and b[i]["close"] < lim and b[i]["end"] <= 890:
            out.append({"start": b[i - 1]["end"], "end": b[i]["end"], "confirm": b[i + 1]["end"], "up": up, "price": b[i + 1]["close"],
                        "back": (b[i]["close"] - b[i + 1]["close"]) / (b[i]["close"] - b[i - 1]["close"])})
    return out


def seg_move(pts: list[dict], start: int, end: int) -> float | None:
    m = {x["end"]: x["close"] for x in five_min(pts)}
    return m[end] / m[start] - 1 if start in m and end in m else None


def pressed(pts: list[dict]) -> int:
    """到最近一分钟为止, 连续压在分时均价线下方的分钟数; 期间没有创当天新低则为 0。"""
    cv = ca = 0.0
    n, low, run_low = 0, float("inf"), False
    for p in pts:
        px = p.get("price")
        if not px:
            continue
        v = float(p.get("手") or 0)
        cv, ca = cv + v, ca + px * v
        if cv and px < ca / cv:
            n += 1
            run_low = run_low or px < low
        else:
            n, run_low = 0, False
        low = min(low, px)
    return n if run_low else 0


def hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def tape_lights(pts: list[dict], iso: list[dict]) -> list[dict]:
    """iso = 已确认行业没跟的急拉段。"""
    n = pressed(pts)
    s = iso[-1] if iso else None
    return [_light("spike", "孤立急拉", "on" if s else "off", f"{hm(s['start'])} 起 {s['up'] * 100:+.1f}%" if s else "没有"),
            _light("press", "压在均价线下", _lv(n, *PRESS_MIN), f"{n} 分钟" if n else "没有", n, PRESS_MIN[1], 240)]


async def _peer_codes(code: str) -> list[str]:
    """同行业其他票(取最近涨停 / 成交额档案里同一行业的, 至多 PEERS 只)。"""
    if code in _industry:
        return _industry[code]
    db = await get_db()
    try:
        cur = await db.execute("SELECT industry FROM stock_tag WHERE stock_code = ? AND industry <> '' ORDER BY snap_date DESC LIMIT 1", (code,))
        row = await cur.fetchone()
        ind = row[0] if row else ""
        if not ind:
            from services.market_data import get_stock_sector_detail
            ind = await get_stock_sector_detail(code)
        cur = await db.execute("SELECT stock_code FROM stock_tag WHERE industry LIKE ? AND stock_code <> ? GROUP BY 1 ORDER BY MAX(snap_date) DESC LIMIT ?",
                               ((ind or "?")[:4] + "%", code, PEERS))
        peers = [r[0] for r in await cur.fetchall()]
    finally:
        await db.close()
    if peers:
        _industry[code] = peers
    return peers


async def isolated_spikes(code: str, name: str, m: dict, prev_close: float | None) -> list[dict]:
    """急拉段里同行业没跟着动的; 同行业取不到 3 只以上时不下判断(不收)。"""
    import services.tdx_client as tdx
    from services.market_review import _limit_pct
    segs = spikes(m.get("points") or [], prev_close, _limit_pct(code, name))
    if not segs:
        return []
    ms = [x for x in await asyncio.gather(*(tdx.minute(p) for p in await _peer_codes(code))) if x and x.get("date") == m.get("date")]
    out = []
    for s in segs:
        mv = [v for x in ms if (v := seg_move(x["points"], s["start"], s["end"])) is not None]
        if len(mv) >= 3 and sum(mv) / len(mv) < SPIKE_PEER:
            out.append({**s, "peer": sum(mv) / len(mv), "n_peer": len(mv)})
    return out


async def daily_bars(code: str, n: int = 60) -> list[dict]:
    from services.market_data import get_historical_data
    df = await get_historical_data(code, n)
    if df is None or df.empty:
        return []
    return [{"date": str(d)[:10], "open": float(o), "high": float(h), "low": float(lo), "close": float(c), "volume": float(v)}
            for d, o, h, lo, c, v in zip(df["日期"], df["开盘"], df["最高"], df["最低"], df["收盘"], df["成交量"]) if o and c]


async def stock_row(code: str, name: str, scope: str, day: str, cost: float | None = None) -> dict:
    import services.tdx_client as tdx
    from services import abnormal_move
    bars = await daily_bars(code)                    # 先拿日线: 红线的备用来源用的是同一份缓存
    ab, m, q = await asyncio.gather(abnormal_move.get(code, day), tdx.minute(code), tdx.quote(code))
    lights = daily_lights(bars)
    price = (q or {}).get("price") or (bars[-1]["close"] if bars else None)
    lights += [x for x in (loss_light(bars, cost), redline_light(ab), price_light(name, price)) if x]
    if m and str(m.get("date") or "").replace("-", "") == day.replace("-", ""):
        lights += tape_lights(m["points"], await isolated_spikes(code, name, m, (q or {}).get("prev_close")))
    pc = (q or {}).get("prev_close")
    return {"code": code, "name": name, "scope": scope, "price": price, "pct": round((price / pc - 1) * 100, 2) if price and pc else None, "lights": lights, "as_of": bars[-1]["date"] if bars else None}


async def held_costs() -> dict[str, float]:
    """{代码: 持仓成本}, 只有 A 股持仓。"""
    from api.portfolio_routes import list_holdings
    return {h.stock_code: h.cost_price for h in await list_holdings() if h.shares and h.cost_price}


async def pool() -> list[tuple[str, str, str]]:
    """[(代码, 名称, 来源)] 去重, 来源按 持仓 > 观察池 > 计划 > 人气 的顺序。"""
    from services.watcher import _held_a_shares, _watched_a_shares
    held = await _held_a_shares()
    out = [(c, n, "持仓") for c, n in held.items()] + [(c, n, "观察池") for c, n in (await _watched_a_shares(held)).items()]
    db = await get_db()
    try:
        cur = await db.execute("SELECT DISTINCT code, name FROM trade_plan WHERE status IN ('active', 'triggered')")
        out += [(r[0], r[1] or r[0], "计划") for r in await cur.fetchall()]
        cur = await db.execute("SELECT day, hm FROM popularity_snap ORDER BY day DESC, hm DESC LIMIT 1")
        last = await cur.fetchone()
        hot = []
        if last:
            cur = await db.execute("SELECT code FROM popularity_snap WHERE day = ? AND hm = ? ORDER BY rank LIMIT ?", (last[0], last[1], HOT_N))
            hot = [r[0][-6:] for r in await cur.fetchall()]
    finally:
        await db.close()
    if hot:
        from services.popularity import fetch_quotes
        q = await asyncio.to_thread(fetch_quotes, hot)
        out += [(c, (q.get(c) or {}).get("name") or c, "人气") for c in hot]
    seen, res = set(), []
    for c, n, s in out:
        if len(c) == 6 and c.isdigit() and c not in seen:
            seen.add(c)
            res.append((c, n, s))
    return res


# ---------------- 市场 ----------------
def rank_pct(hist: list[float], v: float) -> float:
    """v 在 hist 里的分位 0~1。"""
    return sum(1 for x in hist if x <= v) / len(hist) if hist else 0.0


def style_state(id_: str, label: str, a: tuple, b: tuple, ca: dict, cb: dict, w: int = STYLE_W) -> dict | None:
    """ca / cb: {日期: 收盘}。lead = 现在占优的一方; since = 这一方从哪天起占优(差距不到 STYLE_FLIP 的日子沿用原来的一方)。"""
    days = sorted(set(ca) & set(cb))
    if len(days) < w + 2:
        return None
    s = [(days[i], ca[days[i]] / ca[days[i - w]] - cb[days[i]] / cb[days[i - w]]) for i in range(w, len(days))]
    side, since, prev_side = 0, "", 0
    for d, x in s:
        new = side if abs(x) < STYLE_FLIP and side else (1 if x > 0 else -1)
        if d == s[-1][0]:
            prev_side = side
        if new != side:
            side, since = new, d
    mag = sorted(abs(x) for _d, x in s[-250:])
    return {"id": id_, "label": label, "a": a[1], "b": b[1], "diff": round(s[-1][1], 4), "as_of": s[-1][0],
            "lead": a[1] if side > 0 else b[1], "since": since, "days": sum(1 for d, _ in s if d >= since),
            "flipped": bool(prev_side) and prev_side != side, "span": round(mag[int(len(mag) * 0.95)] if len(mag) > 20 else max(mag), 4),
            "strength": round(rank_pct(mag, abs(s[-1][1])), 2), "series": [round(x, 4) for _d, x in s[-40:]]}


async def styles() -> list[dict]:
    import services.tdx_client as tdx
    codes = list({x[i][0] for x in STYLES for i in (2, 3)})
    ks = await asyncio.gather(*(tdx.kline(c, "day", 300) for c in codes))
    cl = {c: {b["date"][:10]: b["close"] for b in (k or {}).get("bars") or []} for c, k in zip(codes, ks)}
    return [x for i, lab, a, b in STYLES if (x := style_state(i, lab, a, b, cl[a[0]], cl[b[0]]))]


async def basis() -> list[dict]:
    """股指期货主力连续相对现货的升贴水(收盘对收盘), 与近一年分位。取不到的品种跳过。"""
    import services.tdx_client as tdx
    from services.market_data import _kline_sina_futures_cn

    async def one(fut, idx, name):
        try:
            f, k = await asyncio.gather(asyncio.to_thread(_kline_sina_futures_cn, fut, 250), tdx.kline(idx, "day", 260))
        except Exception:  # noqa: BLE001
            return None
        spot = {b["date"][:10]: b["close"] for b in (k or {}).get("bars") or []}
        s = [(x["date"][:10], x["close"] / spot[x["date"][:10]] - 1) for x in f if spot.get(x["date"][:10])]
        if len(s) < 30:
            return None
        h = [v for _d, v in s]
        return {"name": name, "date": s[-1][0], "value": round(h[-1], 4), "pct": round(rank_pct(h, h[-1]), 2), "lo": round(min(h), 4), "hi": round(max(h), 4)}
    return [x for x in await asyncio.gather(*(one(*f) for f in FUTURES)) if x]


def crowd_of(rows: list[dict], min_days: int = 60) -> dict | None:
    """rows: [{snap_date, board, share_pct}]。占比在自己历史里 ≥ CROWD 分位的行业, 只看占全市场 1% 以上的。"""
    if not rows:
        return None
    last = max(r["snap_date"] for r in rows)
    hist: dict[str, list[float]] = {}
    for r in rows:
        hist.setdefault(r["board"], []).append(r["share_pct"] or 0)
    out = [{"board": r["board"], "share": r["share_pct"], "pct": round(rank_pct(hist[r["board"]], r["share_pct"]), 2)}
           for r in rows if r["snap_date"] == last and (r["share_pct"] or 0) >= 1 and len(hist[r["board"]]) >= min_days]
    out.sort(key=lambda x: (-x["pct"], -x["share"]))
    return {"date": last, "days": len({r["snap_date"] for r in rows}), "line": CROWD, "top": [x for x in out if x["pct"] >= CROWD][:8]}


async def crowding() -> dict | None:
    db = await get_db()
    try:
        cur = await db.execute("SELECT snap_date, board, share_pct FROM sector_share_history WHERE snap_date IN "
                               "(SELECT DISTINCT snap_date FROM sector_share_history ORDER BY snap_date DESC LIMIT 250)")
        return crowd_of([dict(r) for r in await cur.fetchall()])
    finally:
        await db.close()


def year_end(day: str) -> dict | None:
    """年末结账窗口(11-15 ~ 12-31)里的进度; 不在窗口内返回 None。"""
    from datetime import date
    d = date.fromisoformat(day)
    a, b = date(d.year, 11, 15), date(d.year, 12, 31)
    return {"start": a.isoformat(), "end": b.isoformat(), "pos": round((d - a).days / (b - a).days, 2), "left": (b - d).days} if a <= d <= b else None


async def limits(day: str) -> dict | None:
    from services import market_ebb as me
    frames = me._state(day).get("frames") or []
    f = frames[-1] if frames else None
    if not f:
        raw = await asyncio.to_thread(me._fetch_sync, day.replace("-", ""))
        if not raw:
            return None
        f = {**{k: len(raw[k]) for k in ("zt", "zb", "dt")}, "prem": raw["prem"]}
    z = me.zbl(f)
    return {"zt": f["zt"], "dt": f["dt"], "dt_line": me.DT_LEVEL, "zbl": None if z is None else round(z), "zbl_line": me.ZBL_LEVEL, "prem": f.get("prem")}


# ---------------- 全市场收盘扫描 ----------------
def shape(bars: list[dict], lim: float) -> dict | None:
    """「卡在线下」形态: 20 日涨幅 ≥ STUCK_RUN, 期间最多 STUCK_STREAK 连板, 且盘中涨过 STUCK_TOUCH 又没封住 ≥ STUCK_TOUCHES 次。
    bars 不复权, 窗口里有除权(开盘相对昨收超出涨跌幅)的不判。"""
    if len(bars) < 31:
        return None
    b = bars[-31:]
    if any(not b[i - 1]["close"] or abs(b[i]["open"] / b[i - 1]["close"] - 1) > lim + 0.02 for i in range(1, 31)):
        return None
    run = b[-1]["close"] / b[-21]["close"] - 1
    streak = best = touch = 0
    for i in range(11, 31):
        pc = b[i - 1]["close"]
        sealed = b[i]["close"] / pc - 1 >= lim - 0.003
        streak = streak + 1 if sealed else 0
        best = max(best, streak)
        touch += (not sealed) and b[i]["high"] / pc - 1 >= STUCK_TOUCH
    return {"run20": round(run, 3), "streak": best, "touch": touch,
            "stuck": run >= STUCK_RUN and best <= STUCK_STREAK and touch >= STUCK_TOUCHES}


async def market_scan(day: str) -> dict:
    """最近 20 个交易日上过涨停或成交额前列的票, 逐只看离严重异动线多远与形态。逐只限速, 约两三分钟。"""
    import services.tdx_client as tdx
    from services import abnormal_move as am
    db = await get_db()
    try:
        cur = await db.execute("SELECT stock_code, MAX(name) FROM stock_tag WHERE snap_date >= (SELECT MIN(d) FROM "
                               "(SELECT DISTINCT snap_date d FROM stock_tag ORDER BY d DESC LIMIT 20)) GROUP BY 1")
        uni = [(r[0], r[1] or r[0]) for r in await cur.fetchall() if am.board_of(r[0])]
    finally:
        await db.close()
    idx = {}
    for key, b in am.BOARDS.items():
        k = await tdx.kline(b[1], "day", 60)
        idx[key] = {x["date"][:10]: x["close"] for x in (k or {}).get("bars") or []}
    sem, got, red, stuck = asyncio.Semaphore(2), 0, [], []

    async def one(code, name):
        nonlocal got
        async with sem:
            bars = await tdx.raw_daily(code, 60)
            if not bars:                              # 本机 TDX 偶尔超时, 歇一下再取一次
                await asyncio.sleep(1)
                bars = await tdx.raw_daily(code, 60)
            await asyncio.sleep(0.05)
        if not bars or bars[-1]["date"] != day:
            return
        got += 1
        board = am.board_of(code)
        lim = am.BOARDS[board][4]
        s = shape(bars, lim)
        if not s:
            return
        ab = am.compute(board, [(b["date"], b["close"]) for b in bars], idx[board]) if s["run20"] >= 0.3 else None
        row = {"code": code, "name": name, "run20": s["run20"], "touch": s["touch"], "streak": s["streak"],
               "room": ab["today"]["room"] if ab else None, "hit": bool(ab and ab["today"]["triggered"])}
        vol = [b["volume"] or 0 for b in bars]
        row["huge"] = vol[-1] >= max(vol)
        if ab and (row["hit"] or row["room"] <= ROOM[1]):
            red.append(row)
        if s["stuck"]:
            stuck.append(row)
    await asyncio.gather(*(one(c, n) for c, n in uni))
    red.sort(key=lambda x: (not x["hit"], x["room"]))
    stuck.sort(key=lambda x: -x["run20"])
    return {"date": day, "universe": len(uni), "got": got, "redline": red, "stuck": stuck}


async def save_scan(r: dict) -> None:
    from services.watcher import now_cst
    db = await get_db()
    try:
        await db.execute("INSERT OR REPLACE INTO rule_scan (date, payload, created_at) VALUES (?,?,?)",
                         (r["date"], json.dumps(r, ensure_ascii=False), now_cst().isoformat(timespec="seconds")))
        await db.commit()
    finally:
        await db.close()


async def last_scan() -> dict | None:
    db = await get_db()
    try:
        cur = await db.execute("SELECT payload FROM rule_scan ORDER BY date DESC LIMIT 1")
        r = await cur.fetchone()
    finally:
        await db.close()
    return json.loads(r[0]) if r else None


async def last_tail() -> dict | None:
    s = await last_scan()
    return {"date": s["date"], "rows": s["tail"]} if s and s.get("tail") else None


# ---------------- 看板 ----------------
async def etf_view(day: str) -> dict | None:
    """今天各指数的放量倍数、最近几个交易日逐日最大倍数(补看没盯到的日子)、尾盘最后一根占全天的比重。"""
    from services import etf_burst as eb
    raw = await eb.load(day)
    if not raw:
        return None
    days = sorted({b["date"][:10] for bars in raw.values() for b in bars})
    shown = days[-1]
    past = []
    for d in days[eb.BASE_DAYS:][-5:]:
        s = eb.scan(raw, d)
        past.append({"date": d, "hits": [{"index": p["index"], "ratio": round(p["ratio"], 1), "time": p["time"], "amount": p["amount"], "dir": eb.direction(p["chg"])}
                                         for e in s["episodes"] for p in e["parts"]]})
    return {"date": shown, "groups": eb.scan(raw, shown)["groups"], "past": past}


async def watch_gaps(day: str) -> list[dict]:
    """最近 8 个交易日盘中检测盯了多大一部分(以宽基 ETF 这一项为准, 它从开盘跑到收盘)。"""
    from datetime import date, timedelta
    from services.market_data import _is_a_share_trading_day
    from services.watch_health import coverage_of
    from services.watcher import SCHEDULE
    d0 = date.fromisoformat(day)
    days = [x.isoformat() for x in (d0 - timedelta(days=i) for i in range(20, 0, -1)) if _is_a_share_trading_day(x)][-8:]
    lo, hi = next((s[2], s[3]) for s in SCHEDULE if s[0] == "etf_burst")
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM watch_run_day WHERE detector = 'etf_burst' AND date >= ?", (days[0],))
        return coverage_of([dict(r) for r in await cur.fetchall()], days, lo, hi)
    finally:
        await db.close()


async def _safe(co, what: str, errs: list):
    try:
        return await co
    except Exception as e:  # noqa: BLE001
        errs.append(what)
        print(f"[rule-watch] {what} 失败: {type(e).__name__}: {e}")
        return None


async def _build() -> dict:
    from services import after_hours, analyzers, etf_burst
    from services.watcher import now_cst, today
    day, errs = today(), []
    n = now_cst()

    async def tail():                               # 收盘后用当天的, 收盘前用最近一次存档的
        rows = await etf_burst.closing(day) if n.hour >= 15 else []
        return {"date": day, "rows": rows} if rows else await last_tail()
    etf, sty, bas, crowd, lim, gaps, scan, ah, tl = await asyncio.gather(
        _safe(etf_view(day), "宽基 ETF", errs), _safe(styles(), "风格", errs), _safe(basis(), "期货升贴水", errs),
        _safe(crowding(), "行业拥挤", errs), _safe(limits(day), "涨跌停", errs), _safe(watch_gaps(day), "盯盘记录", errs),
        _safe(last_scan(), "全市场扫描", errs), _safe(after_hours.latest(), "盘后成交", errs), _safe(tail(), "ETF 尾盘", errs))
    sem, costs = asyncio.Semaphore(4), await _safe(held_costs(), "持仓成本", errs) or {}

    async def row(c, n, s):
        async with sem:
            return await _safe(stock_row(c, n, s, day, costs.get(c)), n, errs)
    stocks = [r for r in await asyncio.gather(*(row(*p) for p in await _safe(pool(), "股票范围", errs) or [])) if r]
    verdicts = await asyncio.to_thread(analyzers.verdicts_all, [r["code"] for r in stocks])
    for r in stocks:
        r["verdict"] = verdicts.get(r["code"])
    return {"date": day, "etf": etf, "styles": sty or [], "basis": bas or [], "crowd": crowd, "limits": lim, "year_end": year_end(day),
            "gaps": gaps or [], "scan": scan, "after_hours": ah, "tail": tl, "stocks": stocks, "errors": errs,
            "notes": (analyzers.watch_events_all() or {}).get("rule_watch") or {}}


async def lights_of(code: str, name: str = "") -> dict:
    """单只票: 逐条规则灯(附插件的历史统计)与插件的合并读数。问答工具用。"""
    from services import analyzers
    from services.watcher import today
    errs: list = []
    costs = await _safe(held_costs(), "持仓成本", errs) or {}
    row = await stock_row(code, name or code, "", today(), costs.get(code))
    if not row["as_of"]:
        return {"error": f"{code} 没取到日线, 只支持沪深 A 股"}
    notes = (analyzers.watch_events_all() or {}).get("rule_watch") or {}
    lights = [{"规则": x["label"], "状态": {"on": "达到", "near": "接近", "off": "正常"}[x["level"]], "说明": x["text"],
               **({"历史统计": notes[x["id"]]["short"]} if x["level"] != "off" and (notes.get(x["id"]) or {}).get("short") else {})} for x in row["lights"]]
    v = (await asyncio.to_thread(analyzers.verdicts_all, [code])).get(code)
    return {"code": code, "price": row["price"], "日线截至": row["as_of"], "规则灯": lights, "插件读数": v or "没有(没装插件, 或这只票不在插件的范围里)"}


async def board(force: bool = False) -> dict:
    """整块看板, 缓存 TTL 秒; 同时来的请求只算一次。"""
    async with _lock:
        if force or not _board["data"] or time.time() - _board["at"] > TTL:
            _board.update(data=await _build(), at=time.time())
        return _board["data"]
