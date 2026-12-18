"""板块占全市场成交额份额: 资金往哪个板块聚拢/从哪撤离。

数据 = 同花顺行业板块汇总(90个, 互斥)。份额 = 板块总成交额 / 全部板块合计。
收盘后逐日定格入档(sector_share_history)。页面展示已下线, 档案继续攒: 历史成交占比事后补不回来, 留给研究与问答。
"""
from __future__ import annotations

import asyncio
import datetime


def _fetch_share_sync() -> list:
    import os
    for k in list(os.environ):
        if "proxy" in k.lower():
            os.environ.pop(k, None)
    import akshare as ak
    df = ak.stock_board_industry_summary_ths()
    if df is None or not len(df):
        return []
    total = float(df["总成交额"].sum()) or 1.0
    rows = []
    for _, r in df.iterrows():
        amt = float(r.get("总成交额") or 0)
        rows.append({"board": str(r.get("板块") or ""),
                     "amount_yi": round(amt, 1),
                     "share_pct": round(amt / total * 100, 2),
                     "pct": float(r.get("涨跌幅") or 0),
                     "net_inflow": round(float(r.get("净流入") or 0), 1),
                     "leader": str(r.get("领涨股") or "")})
    rows.sort(key=lambda x: -x["share_pct"])
    return rows


async def archive_today() -> int:
    """收盘后把今日份额定格进档案(eod loop 调用)。返回入档行数。"""
    from database import save_sector_shares
    rows = await asyncio.to_thread(_fetch_share_sync)
    if rows:
        await save_sector_shares(datetime.date.today().isoformat(), rows)
    return len(rows)
