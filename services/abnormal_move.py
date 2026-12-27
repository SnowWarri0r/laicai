"""异常波动偏离值: 个股相对对应基准综指的 3 / 10 / 30 日偏离, 以及次日不触发严重异常波动的价格上沿。

只做客观测算, 不给操作结论。口径(沪深北交易所交易规则, 以交易所公告为准):

- 日偏离值 = 个股当日涨跌幅 − 对应基准指数当日涨跌幅。
- 普通异常波动: 连续 3 个交易日日偏离值累计达 ±20%(沪深主板, 含 ST) / ±30%(创业板、科创板) / ±40%(北交所);
  触发当日计 1 次, 自次一交易日起重新累计。
- 严重异常波动(任一):
  ① 连续 10 个交易日内同向普通异常波动达 4 次(主板)或 3 次(创业板、科创板、北交所);
  ② 10 个交易日区间涨幅 − 基准指数区间涨幅 ≥ +100%;
  ③ 30 个交易日区间涨幅 − 基准指数区间涨幅 ≥ +200%。
- 基准指数: 沪市主板 上证A指 sh000002, 深市主板 深证综指 sz399106, 创业板 创业板综 sz399102,
  科创板 科创综指 sh000680, 北交所 北证50 bj899050。

次日上沿按「基准指数次日收平」估算; 指数实际涨跌会让上沿同向移动。价格为前复权, 区间内若有除权不影响比例。
"""
from __future__ import annotations

import re

BOARDS = {
    # key: (名称, 基准指数, 普通异动阈值, 10 日同向次数上限, 涨跌幅)
    "sh_main": ("沪市主板", "sh000002", 0.20, 4, 0.10),
    "sz_main": ("深市主板", "sz399106", 0.20, 4, 0.10),
    "gem": ("创业板", "sz399102", 0.30, 3, 0.20),
    "star": ("科创板", "sh000680", 0.30, 3, 0.20),
    "bj": ("北交所", "bj899050", 0.40, 3, 0.30),
}
INDEX_NAMES = {"sh000002": "上证A指", "sz399106": "深证综指", "sz399102": "创业板综", "sh000680": "科创综指",
               "bj899050": "北证50"}
SEVERE_10, SEVERE_30 = 1.0, 2.0
WALK = 40          # 普通异动从多少个交易日前开始累计(起点之前的触发不可见, 次数按此窗口近似)
AHEAD = 5          # 腾窗: 往后看几个交易日的 10 日上沿


def board_of(bare: str) -> str | None:
    """6 位 A 股代码 → 板块 key; 场内基金等不适用返回 None。"""
    if not re.fullmatch(r"\d{6}", bare or ""):
        return None
    if bare[:1] in ("8", "4") or bare[:3] == "920":
        return "bj"
    if bare[:3] in ("688", "689"):
        return "star"
    if bare[:2] in ("30",):
        return "gem"
    if bare[:2] in ("60",):
        return "sh_main"
    if bare[:2] in ("00",):
        return "sz_main"
    return None


def _r(x: float | None, n: int = 4):
    return None if x is None else round(x, n)


def compute(board: str, closes: list[tuple[str, float]], index_closes: dict[str, float]) -> dict | None:
    """closes: [(YYYY-MM-DD, 收盘)] 按日期升序(最后一根可为盘中最新价); index_closes: {日期: 指数收盘}。
    数据不足 31 个交易日返回 None。"""
    name, idx_code, thr, n_lim, lim = BOARDS[board]
    rows, last_i = [], None
    for d, c in closes:
        i = index_closes.get(d, last_i)
        if c and i:
            rows.append((d, float(c), float(i)))
            last_i = i
    if len(rows) < 31:
        return None
    C = [r[1] for r in rows]
    I = [r[2] for r in rows]
    t = len(rows) - 1
    dev = [0.0] + [(C[k] / C[k - 1] - 1) - (I[k] / I[k - 1] - 1) for k in range(1, len(rows))]

    # 普通异动逐日累计: 窗口 = 最近 3 日且不早于上次触发的次日
    start, triggers = max(1, t - WALK), []
    for k in range(start, t + 1):
        s = sum(dev[max(start, k - 2):k + 1])
        if s >= thr or s <= -thr:
            triggers.append({"date": rows[k][0], "dir": "up" if s > 0 else "down", "sum": _r(s)})
            start = k + 1
    d3 = sum(dev[max(start, t - 2):t + 1])
    recent = [x for x in triggers if x["date"] >= rows[t - 9][0]]
    n_up = sum(1 for x in recent if x["dir"] == "up")

    d10 = (C[t] / C[t - 10] - 1) - (I[t] / I[t - 10] - 1)
    d30 = (C[t] / C[t - 30] - 1) - (I[t] / I[t - 30] - 1)

    # 次日上沿(指数收平): 10 日 / 30 日 / 普通异动(仅当再触发一次就凑满同向次数时才算严重)
    cap10 = C[t - 9] * (1 + SEVERE_10 + I[t] / I[t - 9] - 1)
    cap30 = C[t - 29] * (1 + SEVERE_30 + I[t] / I[t - 29] - 1)
    s2 = sum(dev[max(start, t - 1):t + 1])
    cap_ord = C[t] * (1 + thr - s2)
    n_up_next = sum(1 for x in triggers if x["dir"] == "up" and x["date"] >= rows[t - 8][0])
    ord_fills = n_up_next + 1 >= n_lim
    caps = [("10日偏离", cap10), ("30日偏离", cap30)] + ([("同向异动次数", cap_ord)] if ord_fills else [])
    why, cap = min(caps, key=lambda x: x[1])
    limit_up = round(C[t] * (1 + lim) + 1e-9, 2)

    # 当天(最后一根)的红线: 按指数当天实际涨跌, 最后一根价格涨到多少就触发严重异动。盘中最后一根是最新价时,
    # 这就是「尾盘离红线还有多远」; 已触发 = 10 / 30 日偏离越线, 或同向普通异动次数已凑满。
    c10 = C[t - 10] * (1 + SEVERE_10 + I[t] / I[t - 10] - 1)
    c30 = C[t - 30] * (1 + SEVERE_30 + I[t] / I[t - 30] - 1)
    today_caps = [("10日偏离", c10), ("30日偏离", c30)]
    today_hit = any(x["date"] == rows[t][0] for x in triggers)
    n_up_before = sum(1 for x in triggers if x["dir"] == "up" and rows[t - 9][0] <= x["date"] < rows[t][0])
    if not today_hit and n_up_before + 1 >= n_lim:
        s_prev = sum(dev[max(start, t - 2):t])
        today_caps.append(("同向异动次数", C[t - 1] * (1 + thr - s_prev + I[t] / I[t - 1] - 1)))
    t_why, t_cap = min(today_caps, key=lambda x: x[1])
    triggered = [w for w, ok in (("10日偏离", d10 >= SEVERE_10), ("30日偏离", d30 >= SEVERE_30),
                                 ("同向异动次数", n_up >= n_lim)) if ok]

    # 腾窗: 价格与指数都不动时, 往后第 k 个交易日的 10 日上沿(早期涨幅滑出窗口后上沿抬升)
    ahead = []
    for k in range(1, AHEAD + 1):
        b = t - 10 + k
        if b <= t:
            ahead.append({"in_days": k, "cap10": _r(C[b] * (1 + SEVERE_10 + I[t] / I[b] - 1), 2),
                          "space": _r(C[b] * (1 + SEVERE_10 + I[t] / I[b] - 1) / C[t] - 1)})
    return {
        "board": name, "index": idx_code, "index_name": INDEX_NAMES[idx_code], "as_of": rows[t][0],
        "close": _r(C[t], 3),
        "ordinary": {"threshold": thr, "d3": _r(d3), "space": _r(thr - d3),
                     "recent_up": n_up, "limit": n_lim, "triggers": triggers[-6:]},
        "severe": {"d10": _r(d10), "d30": _r(d30), "space10": _r(SEVERE_10 - d10), "space30": _r(SEVERE_30 - d30)},
        "next_day": {"cap": _r(cap, 2), "cap_pct": _r(cap / C[t] - 1), "binding": why,
                     "cap10": _r(cap10, 2), "cap30": _r(cap30, 2), "cap_ordinary": _r(cap_ord, 2) if ord_fills else None,
                     "limit_up": limit_up, "limit_up_crosses": limit_up >= cap},
        "today": {"cap": _r(t_cap, 2), "room": _r(t_cap / C[t] - 1), "binding": t_why, "triggered": triggered},
        "window_ahead": ahead,
        "note": "次日上沿按基准指数收平估算; 普通异动次数只统计最近约 40 个交易日内可见的触发。口径以交易所公告为准。",
    }


def _patch_today(closes: list, day: str, q: dict | None) -> list:
    """最后一根早于 day 时用实时行情补当天: 昨收与最后一根相符(0.2% 内)且当天有成交才补(停牌、当天除权不补)。"""
    pc, px = (q or {}).get("prev_close"), (q or {}).get("price")
    if closes and closes[-1][0] < day and pc and px and (q.get("volume_hand") or 0) > 0 \
            and abs(pc / closes[-1][1] - 1) < 0.002:
        return closes + [(day, px)]
    return closes


async def _backup_closes(bare: str) -> list:
    """TDX 的个股前复权日线偶尔取不到(它的上游限流): 改用主行情源的前复权日线。"""
    from services.market_data import get_historical_data
    df = await get_historical_data(bare, 60)
    return [] if df is None or df.empty else [(str(d)[:10], float(c)) for d, c in zip(df["日期"], df["收盘"])]


async def get(code: str, live_day: str = "") -> dict | None:
    """取数并测算; TDX 未启用、非沪深北 A 股或数据不足返回 None。
    live_day: 盘中调用时传当天日期, 个股与指数的日 K 缺当天那根时都用实时行情补上。"""
    import services.tdx_client as tdx
    bare = (code or "")[-6:]
    board = board_of(bare)
    if not board or not tdx.is_enabled():
        return None
    k = await tdx.kline(bare, "day", 60)
    ik = await tdx.kline(BOARDS[board][1], "day", 60)
    if not ik:
        return None
    closes = [(b["date"][:10], b["close"]) for b in k["bars"]] if k else await _backup_closes(bare)
    if not closes:
        return None
    icl = sorted((b["date"][:10], b["close"]) for b in ik["bars"])
    if live_day and icl and icl[-1][0] < live_day:
        icl = _patch_today(icl, live_day, await tdx.quote(BOARDS[board][1]))
    idx = dict(icl)
    # 收盘后到日线更新前, 个股当日 K 线会暂时缺失而指数已有: 用实时行情补当天
    last_idx = max(idx)
    if closes and closes[-1][0] < last_idx:
        closes = _patch_today(closes, last_idx, await tdx.quote(bare))
    return compute(board, closes, idx)
