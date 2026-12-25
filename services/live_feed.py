"""盘中文字直播(来自可选的扩展数据源 provider 的 live_feed 能力)。没接 provider 时一律为空。

直播是对盘面异动的逐条描述, 每条带关联个股与发布时的涨跌幅。这里只做缓存和按个股筛选,
给快讯和「查个股新闻」当材料: 某只票盘中异动时, 直播里往往有一句它跟着哪条线动。
"""
from __future__ import annotations

import time

CACHE_S = 120
_cache: dict = {"at": 0.0, "data": None}


async def fetch(force: bool = False) -> list[dict]:
    from services.providers import gateway
    if not force and _cache["data"] is not None and time.time() - _cache["at"] < CACHE_S:
        return _cache["data"]
    r = await gateway.try_call("live_feed")
    items = r if isinstance(r, list) else []
    if items or _cache["data"] is None:
        _cache.update(at=time.time(), data=items)
    return items or (_cache["data"] or [])


def mentions(items: list[dict], code: str) -> list[dict]:
    """提到这只票的条目(按关联个股, 不按正文模糊匹配)。"""
    bare = (code or "")[-6:]
    return [it for it in items if any(s.get("code") == bare for s in it.get("stocks") or [])]


def brief(it: dict, focus: str = "") -> dict:
    """给模型看的精简条目: 时间、正文、关联个股及当时涨跌幅; focus 那只放最前。"""
    st = sorted(it.get("stocks") or [], key=lambda s: s.get("code") != (focus or "")[-6:])
    out = {"time": it.get("time"), "text": it.get("text")}
    if st:
        out["stocks"] = [s.get("name", "") + ("" if s.get("pct") is None else " %+.2f%%" % s["pct"]) for s in st[:6]]
    if it.get("plate"):
        out["plate"] = it["plate"]
    if it.get("auto"):
        out["auto"] = True
    return out
