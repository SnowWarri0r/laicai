"""交易所重点监控名单(来自可选的扩展数据源 provider 的 key_monitors 能力)。没接 provider 时一律返回空。

重点监控期内交易所会盯这只票的异常交易; 期满(end 当天收盘后)解除。这里只报「在不在名单里、到哪天、
监控期以来涨跌多少」这些事实。
"""
from __future__ import annotations

import time

CACHE_S = 600
_cache: dict = {"at": 0.0, "data": None}


async def fetch(force: bool = False) -> dict | None:
    """{"current": [...], "recent": [...]}, 10 分钟缓存; provider 没接或取数失败返回 None。"""
    from services.providers import gateway
    if not force and _cache["data"] is not None and time.time() - _cache["at"] < CACHE_S:
        return _cache["data"]
    r = await gateway.try_call("key_monitors")
    if not isinstance(r, dict) or "current" not in r:
        return None
    _cache.update(at=time.time(), data=r)
    return r


def find(data: dict | None, code: str) -> dict | None:
    """某只票在名单里的那一项, 附 state: current(监控中) / recent(近期结束); 不在返回 None。"""
    bare = (code or "")[-6:]
    for state in ("current", "recent"):
        for it in (data or {}).get(state) or []:
            if it.get("code") == bare:
                return {**it, "state": state}
    return None


def with_change(item: dict | None, price: float | None) -> dict | None:
    """监控期以来涨跌 = 现价 / 监控开始前一交易日收盘 − 1(只给监控中的)。"""
    if not item:
        return None
    base = item.get("base_close")
    if item.get("state") == "current" and base and price:
        return {**item, "change": round(price / base - 1, 4)}
    return item


async def lookup(code: str) -> dict | None:
    item = find(await fetch(), code)
    if not item or item["state"] != "current":
        return item
    import services.tdx_client as tdx
    q = await tdx.quote(code[-6:]) if tdx.is_enabled() else None
    return with_change(item, (q or {}).get("price"))
