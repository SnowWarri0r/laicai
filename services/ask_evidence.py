"""问答证据溯源: 每轮工具调用的结果抽成一条条依据(哪个工具、查的哪只票、数据截至哪天、属于哪一类),
随答案推给前端并存进消息 meta, 答案下方列出这次回答用到了什么数据。

类别 tier:
  fact     本机工具取到的行情、财务、账本等事实数据      页面标「实测」
  rule     规则库、纪律手册、个股档案、过往问答这类既有认识  页面标「规则」
  opinion  新闻、快讯、网页、星球等第三方文本            页面标「观点」
数据日期早于最近一个已收盘的 A 股交易日的标 stale(较旧); 工具报错的标 ok=False。
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone

_CST = timezone(timedelta(hours=8))

SKIP = frozenset({"load_guide", "remember", "calc", "resolve_stock", "dispatch_tasks", "get_tasks", "schedule_task",
                  "cancel_scheduled", "save_trade_plan", "web_search"})
RULE = frozenset({"search_rule_library", "search_rule_notes", "search_handbook", "get_stock_notes", "search_past_asks",
                  "get_thesis", "get_trade_plans"})
OPINION = frozenset({"get_news", "get_market_news", "read_url", "get_zsxq_digest", "search_zsxq", "read_zsxq_file"})
_DATE_KEYS = ("as_of", "last_date", "统计交易日", "trade_date", "date", "latest_time", "数据截至", "time")
_DATE_RE = re.compile(r"(20\d\d)-?(\d\d)-?(\d\d)")
_MD_RE = re.compile(r"^(\d{1,2})-(\d{1,2})")
_CODE_RE = re.compile(r"^(\d{6}|\d{5}|[A-Z]{1,5})$")


def tier_of(tool: str) -> str:
    return "rule" if tool in RULE else "opinion" if tool in OPINION else "fact"


def _as_of(out: dict, today: str) -> str:
    """输出里的数据日期, 统一成 YYYY-MM-DD(带时刻的保留 HH:MM)。找不到返回空。"""
    for k in _DATE_KEYS:
        v = out.get(k)
        if not isinstance(v, str) or not v.strip():
            continue
        v = v.strip()
        m = _DATE_RE.search(v)
        if m:
            day = f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
            hm = re.search(r"\b(\d\d:\d\d)", v[m.end():])
            return day + (f" {hm.group(1)}" if hm else "")
        m = _MD_RE.match(v)
        if m:
            return f"{today[:4]}-{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    rows = out.get("daily_pct")
    if isinstance(rows, list) and rows and isinstance(rows[-1], dict) and rows[-1].get("date"):
        return _as_of({"date": str(rows[-1]["date"])}, today)
    return ""


def _entity(args: dict, out: dict) -> str:
    name = next((str(out[k]) for k in ("name", "名称", "stock_name") if isinstance(out.get(k), str) and out[k]), "")
    code = str(out.get("code") or args.get("code") or args.get("symbol") or "").strip()
    if code and not _CODE_RE.match(code.upper()):
        code = ""
    if name and code:
        return f"{name}({code})"
    if name or code:
        return name or code
    q = args.get("query") or args.get("keyword") or args.get("url") or ""
    return str(q)[:30]


def last_closed_day(now: datetime | None = None) -> str:
    """最近一个已收盘的 A 股交易日(15:00 前算前一个交易日)。"""
    from services.market_data import _is_a_share_trading_day
    n = now or datetime.now(_CST)
    d = n.date()
    if n.hour < 15:
        d -= timedelta(days=1)
    for _ in range(15):
        if _is_a_share_trading_day(d):
            return d.isoformat()
        d -= timedelta(days=1)
    return d.isoformat()


def extract(tool: str, args: dict | None, out, now: datetime | None = None, closed_day: str = "") -> dict | None:
    """一次工具调用 → 一条依据; 过程类工具返回 None。"""
    if not tool or tool in SKIP:
        return None
    from services.stock_agent import _TOOL_CN
    args = args or {}
    n = now or datetime.now(_CST)
    item = {"tool": tool, "label": _TOOL_CN.get(tool, tool), "tier": tier_of(tool), "ok": True}
    if not isinstance(out, dict):
        return {**item, "entity": _entity(args, {}), "as_of": n.strftime("%Y-%m-%d %H:%M"), "stale": False}
    if out.get("error"):
        return {**item, "ok": False, "entity": _entity(args, out), "as_of": "", "stale": False,
                "err": str(out["error"])[:60]}
    as_of = _as_of(out, n.strftime("%Y-%m-%d"))
    if not as_of:
        as_of = n.strftime("%Y-%m-%d %H:%M")
    stale = bool(out.get("stale")) or (item["tier"] != "rule" and closed_day != "" and as_of[:10] < closed_day)
    return {**item, "entity": _entity(args, out), "as_of": as_of, "stale": stale}


def merge(acc: list[dict], items: list[dict]) -> list[dict]:
    """同一工具查同一对象只留最后一次; 返回这次新增或更新的条目。"""
    fresh = []
    for it in items:
        if not it:
            continue
        key = (it["tool"], it["entity"])
        for i, old in enumerate(acc):
            if (old["tool"], old["entity"]) == key:
                acc[i] = it
                break
        else:
            acc.append(it)
        fresh.append(it)
    return fresh
