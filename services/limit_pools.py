"""涨停 / 炸板 / 跌停 / 昨日涨停 四个股票池的统一取数。

主源是同花顺金融数据服务(需要 HITHINK_FINANCE_API_KEY), 拿不到时逐池退回东财(akshare)。
两源统一成同一套行结构, 口径对齐东财: 去掉 ST。北交所与新股留给调用方按需过滤。

  zt   涨停   code name pct lb seal first_time open_times reason industry
  zb   炸板   code name pct open_times
  dt   跌停   code name pct
  prev 昨日涨停今日表现  code name pct prev_lb

同花顺没有「昨日涨停今日表现」池: 当天用上一交易日的涨停池 + 今天的批量快照拼出来;
查过去某天时退回东财。同花顺涨停池不带所属行业(industry 为 None), 有涨停原因(reason)。
"""
from __future__ import annotations

import datetime
import os
import re
import time

_BASE = "https://fuyao.aicubes.cn/api/a-share"
_CST = datetime.timezone(datetime.timedelta(hours=8))
_PAGE = 200
_SNAP_CHUNK = 50


def _key() -> str | None:
    return os.environ.get("HITHINK_FINANCE_API_KEY") or None


def _date_ms(d8: str) -> int:
    d = datetime.datetime.strptime(d8, "%Y%m%d").replace(tzinfo=_CST)
    return int(d.timestamp() * 1000)


def _is_st(name, flag=None) -> bool:
    return bool(flag) or "ST" in str(name or "").upper()


def _lb(text, cnt) -> int:
    """连板数按东财口径: 只认连续涨停。「5天4板」这类不连续的记 1。"""
    t = str(text or "")
    m = re.match(r"(\d+)连板", t)
    if m:
        return int(m.group(1))
    if t.startswith("首板") or "天" in t:
        return 1
    try:
        return max(1, int(cnt))
    except (TypeError, ValueError):
        return 1


def _f(x):
    try:
        return float(x)
    except (TypeError, ValueError):
        return None


# ── 同花顺 ─────────────────────────────────────────────

class _ThsError(Exception):
    pass


def _session():
    import requests
    s = requests.Session()
    s.trust_env = False
    s.headers["X-api-key"] = _key() or ""
    return s


def _get(s, path: str, params: dict) -> dict:
    for attempt in range(3):
        r = s.get(f"{_BASE}/{path}", params=params, timeout=10)
        j = r.json()
        code = j.get("code")
        if code == 0:
            return j.get("data") or {}
        if code in (4001, 5001, 5002, 5003):
            time.sleep(0.5 * 2 ** attempt)
            continue
        raise _ThsError(f"{path} code={code} {j.get('message')}")
    raise _ThsError(f"{path} 重试后仍失败")


def _pages(s, path: str, d8: str) -> list[dict]:
    out, page = [], 1
    while True:
        data = _get(s, path, {"date_ms": _date_ms(d8), "size": _PAGE, "page": page})
        out += data.get("item") or []
        pages = (data.get("pagination") or {}).get("pages") or 1
        if page >= pages:
            return out
        page += 1


def _ths_zt(s, d8):
    rows = []
    for x in _pages(s, "special-data/limit-up-pool", d8):
        if _is_st(x.get("name"), x.get("is_st")):
            continue
        rows.append({"code": x.get("ticker"), "name": x.get("name"), "pct": _f(x.get("price_change_ratio_pct")),
                     "lb": _lb(x.get("continue_day_text"), x.get("continue_day_cnt")),
                     "seal": _f(x.get("seal_money")), "first_time": x.get("limit_up_time"),
                     "open_times": x.get("open_times"), "reason": x.get("limit_up_reason"), "industry": None,
                     "thscode": x.get("thscode")})
    return rows


def _ths_zb(s, d8):
    return [{"code": x.get("ticker"), "name": x.get("name"), "pct": _f(x.get("price_change_ratio_pct")),
             "open_times": x.get("open_times")}
            for x in _pages(s, "special-data/limit-break-pool", d8) if not _is_st(x.get("name"))]


def _ths_dt(s, d8):
    return [{"code": x.get("ticker"), "name": x.get("name"), "pct": _f(x.get("price_change_ratio_pct"))}
            for x in _pages(s, "special-data/limit-down-pool", d8) if not _is_st(x.get("name"))]


def _ths_prev(s, d8):
    """今天的昨日涨停表现 = 上一交易日涨停池 + 今天快照。"""
    y = _prev_trading_day(d8)
    yest = _ths_zt(s, y)
    if not yest:
        return []
    pct = {}
    codes = [r["thscode"] for r in yest if r.get("thscode")]
    for i in range(0, len(codes), _SNAP_CHUNK):
        data = _get(s, "prices/snapshot", {"thscodes": ",".join(codes[i:i + _SNAP_CHUNK])})
        for q in data.get("item") or []:
            pct[q.get("thscode")] = _f(q.get("price_change_ratio_pct"))
    return [{"code": r["code"], "name": r["name"], "pct": pct.get(r["thscode"]), "prev_lb": r["lb"]}
            for r in yest]


def _prev_trading_day(d8: str) -> str:
    from services.market_data import _is_a_share_trading_day
    d = datetime.datetime.strptime(d8, "%Y%m%d").date()
    for _ in range(20):
        d -= datetime.timedelta(days=1)
        if _is_a_share_trading_day(d):
            break
    return d.strftime("%Y%m%d")


# ── 东财(退路) ─────────────────────────────────────────

def _em(fn_name: str, d8: str):
    import akshare as ak
    try:
        df = getattr(ak, fn_name)(date=d8)
    except Exception:  # noqa: BLE001  池子当天为空时 akshare 会抛
        return None
    return df.to_dict("records") if df is not None else None


def _em_zt(d8):
    rows = _em("stock_zt_pool_em", d8)
    return None if rows is None else [
        {"code": str(r.get("代码")), "name": r.get("名称"), "pct": _f(r.get("涨跌幅")),
         "lb": int(_f(r.get("连板数")) or 1), "seal": _f(r.get("封板资金")),
         "first_time": str(r.get("首次封板时间") or "")[:5] or None, "open_times": r.get("炸板次数"),
         "reason": None, "industry": r.get("所属行业")} for r in rows]


def _em_zb(d8):
    rows = _em("stock_zt_pool_zbgc_em", d8)
    return None if rows is None else [
        {"code": str(r.get("代码")), "name": r.get("名称"), "pct": _f(r.get("涨跌幅")),
         "open_times": r.get("炸板次数")} for r in rows]


def _em_dt(d8):
    rows = _em("stock_zt_pool_dtgc_em", d8)
    return None if rows is None else [
        {"code": str(r.get("代码")), "name": r.get("名称"), "pct": _f(r.get("涨跌幅"))} for r in rows]


def _em_prev(d8):
    rows = _em("stock_zt_pool_previous_em", d8)
    return None if rows is None else [
        {"code": str(r.get("代码")), "name": r.get("名称"), "pct": _f(r.get("涨跌幅")),
         "prev_lb": int(_f(r.get("昨日连板数")) or 1)} for r in rows]


# ── 对外 ──────────────────────────────────────────────

_EM = {"zt": _em_zt, "zb": _em_zb, "dt": _em_dt, "prev": _em_prev}
_THS = {"zt": _ths_zt, "zb": _ths_zb, "dt": _ths_dt, "prev": _ths_prev}


def fetch(d8: str, pools=("zt", "zb", "dt", "prev")) -> dict:
    """{池名: 行列表 | None, "source": {池名: "ths"|"em"|None}}。None = 两源都没拿到。"""
    today = datetime.datetime.now(_CST).strftime("%Y%m%d")
    s = _session() if _key() else None
    out, src = {}, {}
    for p in pools:
        rows, used = None, None
        if s is not None and (p != "prev" or d8 == today):
            try:
                rows, used = _THS[p](s, d8), "ths"
            except Exception:  # noqa: BLE001  网络/限流/授权问题都退回东财
                rows = None
        if rows is None:
            rows = _EM[p](d8)
            used = "em" if rows is not None else None
        out[p], src[p] = rows, used
    out["source"] = src
    return out


def fill_industry(zt: list[dict]) -> None:
    """同花顺涨停池不带所属行业: 用全 A 行业表(东财行业, 1h 缓存)补上, 补不上的留空。"""
    if all(r.get("industry") for r in zt):
        return
    try:
        from services.etf_xray import industry_map
        imap = industry_map()
    except Exception:  # noqa: BLE001
        return
    for r in zt:
        if not r.get("industry") and r.get("code") in imap:
            r["industry"] = imap[r["code"]][1] or None
