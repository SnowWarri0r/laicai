"""顶底线: 价格在近 75 根 K 线高低区间里的位置, 平滑后取反, 0~100, 越高越超卖(低位), 越低越超买(高位)。

算式同通达信常见的「顶底图」主线:
    低点 = LLV(LOW, 75), 高点 = HHV(HIGH, 75)
    收盘位 = SMA((CLOSE − 低点) / ((高点 − 低点) / 100), 20, 1)
    强弱 = 3 × 收盘位 − 2 × SMA(收盘位, 15, 1)
    顶底线 = 100 − 强弱
SMA(X, N, M) 为通达信递推均线 Y = (M·X + (N−M)·Y′) / N, 首值取 X。递推结果与起算点有关, 但旧值的权重按
(19/20)^n 衰减, 取数时每个周期都拿几百根, 起点的影响可以忽略。

位置: ≥ LOW_LINE 为低位, ≤ HIGH_LINE 为高位, 其余中位。60 分与 30 分合判: 两级都在低位才算低位,
任一在高位就算高位, 其余中位; 缺一级判不了。只描述位置, 不给操作结论。
"""
from __future__ import annotations

WINDOW, SMOOTH, SIGNAL = 75, 20, 15
LOW_LINE, HIGH_LINE = 80.0, 20.0
PERIODS = {"day": ("日线", "day"), "60m": ("60分", "hour"), "30m": ("30分", "minute30")}
BARS = 600
INDEX = "sh000001"


def _sma(xs: list, n: int, m: int = 1) -> list:
    out, y = [], None
    for x in xs:
        if x is None:
            out.append(y)
            continue
        y = x if y is None else (m * x + (n - m) * y) / n
        out.append(y)
    return out


def line(bars: list[dict]) -> list:
    """bars: [{high, low, close}] 时间升序 → 与之等长的顶底线序列(区间无波动的根为 None)。"""
    pos = []
    for i, b in enumerate(bars):
        w = bars[max(0, i - WINDOW + 1):i + 1]
        lo, hi = min(x["low"] for x in w), max(x["high"] for x in w)
        pos.append(None if hi <= lo else (b["close"] - lo) / ((hi - lo) / 100))
    p = _sma(pos, SMOOTH)
    q = _sma(p, SIGNAL)
    return [None if a is None or b is None else 100 - (3 * a - 2 * b) for a, b in zip(p, q)]


def level_of(v: float | None) -> str | None:
    if v is None:
        return None
    return "低位" if v >= LOW_LINE else "高位" if v <= HIGH_LINE else "中位"


def combine(h60: str | None, m30: str | None) -> str | None:
    if not h60 or not m30:
        return None
    if "高位" in (h60, m30):
        return "高位"
    return "低位" if h60 == m30 == "低位" else "中位"


def patch_day(bars: list[dict], day: str, q: dict | None) -> list[dict]:
    """日 K 缺 day 这根(收盘后到日线更新前会暂时缺)时用实时行情补: 昨收与最后一根相符、当天有成交才补。"""
    q = q or {}
    if not bars or bars[-1]["date"][:10] >= day or not all(q.get(k) for k in ("price", "high", "low", "prev_close")) \
            or not (q.get("volume_hand") or 0) > 0 or abs(q["prev_close"] / bars[-1]["close"] - 1) >= 0.002:
        return bars
    return bars + [{"date": f"{day} 15:00", "high": q["high"], "low": q["low"], "close": q["price"]}]


async def _one(code: str, tail: int) -> dict:
    import services.tdx_client as tdx
    raw = {key: ((await tdx.kline(code, kt, BARS)) or {}).get("bars") or [] for key, (_l, kt) in PERIODS.items()}
    ref = max((b[-1]["date"][:10] for k, b in raw.items() if k != "day" and b), default="")
    if raw["day"] and ref and raw["day"][-1]["date"][:10] < ref:
        raw["day"] = patch_day(raw["day"], ref, await tdx.quote(code))
    out = {}
    for key, (label, _kt) in PERIODS.items():
        bars = raw[key]
        vals = line(bars) if len(bars) >= WINDOW else []
        if not vals or vals[-1] is None:
            out[key] = None
            continue
        v = vals[-1]
        out[key] = {"label": label, "value": round(v, 1), "level": level_of(v), "at": bars[-1]["date"][:16],
                    "series": [[b["date"][:16], round(x, 1)] for b, x in zip(bars[-tail:], vals[-tail:]) if x is not None]
                    if tail else []}
    lv = lambda k: (out.get(k) or {}).get("level")
    out["combined"] = combine(lv("60m"), lv("30m"))
    return out


async def get(code: str, tail: int = 60) -> dict | None:
    """个股(或指数)三个周期的顶底线 + 60/30 合判, 附大盘(上证指数)的同口径; TDX 未启用返回 None。"""
    import services.tdx_client as tdx
    if not tdx.is_enabled():
        return None
    me = await _one(code, tail)
    if not any(me.get(k) for k in PERIODS):
        return None
    mk = await _one(INDEX, 0) if code[-6:] != INDEX[-6:] or not code.startswith("sh") else me
    market = {k: ({kk: vv for kk, vv in (mk.get(k) or {}).items() if kk != "series"} or None) for k in PERIODS}
    return {"code": code, **me, "market": {**market, "combined": mk.get("combined"), "name": "上证指数"},
            "lines": {"low": LOW_LINE, "high": HIGH_LINE},
            "note": f"顶底线 0~100, 越高越超卖: ≥{LOW_LINE:g} 低位, ≤{HIGH_LINE:g} 高位; 60/30 分合判两级都低位才算低位, "
                    "任一高位即高位。只描述价格在近 75 根 K 线区间里的位置, 不构成买卖建议。"}
