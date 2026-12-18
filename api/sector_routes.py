"""板块对照接口: 持仓个股相对所属板块的强弱(绩效页的板块雷达)与单板块 K 线。"""
from __future__ import annotations
import asyncio

from fastapi import APIRouter

from database import get_all_holdings
from services.sector_compare import get_sector_compare
from services.market_data import is_a_share

router = APIRouter(prefix="/api/sector", tags=["sector"])

@router.get("/compare/{stock_code}")
async def compare_one(stock_code: str, force: bool = False):
    return await get_sector_compare(stock_code, force=force)


@router.get("/compare-all")
async def compare_all(force: bool = False):
    holdings = await get_all_holdings()
    # 只比当前真持仓 (shares>0): 已清仓的票不该出现在板块雷达里
    holdings = [h for h in holdings
                if is_a_share(h["stock_code"]) and float(h.get("shares") or 0) > 0]
    if not holdings:
        return {"holdings": []}
    results = await asyncio.gather(
        *(get_sector_compare(h["stock_code"], force=force) for h in holdings),
        return_exceptions=True,
    )
    out = []
    for h, r in zip(holdings, results):
        if isinstance(r, Exception):
            continue
        r["stock_name"] = h.get("stock_name", "")
        out.append(r)
    return {"holdings": out}


@router.get("/kline")
async def sector_kline(market: str = "A", key: str = "", days: int = 60):
    """单个 A 股板块(同花顺板块名)的日 K, 放大图按 days 拉。market 只认 A(港美股板块扫描已下线)。"""
    days = max(10, min(int(days or 60), 250))
    if not key or (market or "A").upper() != "A":
        return {"kline": [], "count": 0}
    from services.sector_compare import _fetch_ths_kline_sync, _ohlc_point
    try:
        rows = await asyncio.to_thread(_fetch_ths_kline_sync, key, days)
    except Exception as e:
        print(f"[sector-kline] {key} failed: {e}")
        rows = []
    tail = [_ohlc_point(k) for k in (rows or [])[-days:]]
    return {"kline": tail, "count": len(tail)}
