"""盘后固定价格交易: 15:05~15:30 按当日收盘价成交的金额, 占全天成交额多大。

这段成交不影响价格, 平时占比很小。占比突然放大只说明有大单选择在这里成交, 不分买方主动还是卖方主动。
全市场收盘后扫一遍(腾讯批量行情: 第 58 项 = 盘后成交额(万元), 59 = 盘后手数, 37 = 全天成交额(万元)),
金额 ≥ KEEP_AMT 或占比 ≥ KEEP_RATIO 的存档。
"""
from __future__ import annotations

import asyncio
import time

from database import get_db

RATIO, AMOUNT = 0.03, 2e7        # 达到: 占全天 ≥3% 且金额 ≥2000 万
KEEP_RATIO, KEEP_AMT = 0.01, 3e6
BATCH, GAP = 60, 0.12


def parse(text: str) -> list[dict]:
    """腾讯行情文本 → [{code, name, price, pct, total 全天成交额, amount 盘后成交额, ratio, time}]; 停牌与字段不全的跳过。"""
    out = []
    for line in text.split(";"):
        f = line.split('"', 1)[-1].split("~")
        if len(f) < 60 or len(f[2]) != 6:
            continue
        try:
            total, amt = float(f[37] or 0) * 1e4, float(f[58] or 0) * 1e4
            if total <= 0:
                continue
            out.append({"code": f[2], "name": f[1], "price": float(f[3]), "pct": float(f[32] or 0), "total": total,
                        "amount": amt, "ratio": amt / total, "time": f[30]})
        except ValueError:
            continue
    return out


def _fetch_sync(codes: list[str]) -> list[dict]:
    from services.popularity import _UA, _qq_symbol, _session
    out, s = [], _session()
    for i in range(0, len(codes), BATCH):
        try:
            r = s.get("https://qt.gtimg.cn/q=" + ",".join(_qq_symbol(c) for c in codes[i:i + BATCH]),
                      headers={"User-Agent": _UA, "Referer": "https://gu.qq.com/"}, timeout=8)
            out += parse(r.content.decode("gbk", "replace"))
        except Exception:  # noqa: BLE001
            pass
        time.sleep(GAP)
    return out


async def scan(day: str) -> dict:
    """全市场扫一遍并存档。返回 {got, total, hits}; hits = 达到提醒线的, 按占比从高到低, 带 60 日位置。"""
    import services.tdx_client as tdx
    from services.abnormal_move import board_of
    codes = [c for c in await tdx.all_codes() if board_of(c)]
    d8 = day.replace("-", "")
    rows = [r for r in await asyncio.to_thread(_fetch_sync, codes) if r["time"][:8] == d8]
    hits = sorted((r for r in rows if r["ratio"] >= RATIO and r["amount"] >= AMOUNT), key=lambda r: -r["ratio"])
    for r in hits:
        b = await tdx.raw_daily(r["code"], 60)
        lo, hi = (min(x["low"] for x in b), max(x["high"] for x in b)) if b else (0, 0)
        r["pos60"] = round((r["price"] - lo) / (hi - lo), 2) if hi > lo else None
    db = await get_db()
    try:
        await db.executemany("INSERT OR REPLACE INTO after_hours_day (date, code, name, amount, ratio, pct, pos60) VALUES (?,?,?,?,?,?,?)",
                             [(day, r["code"], r["name"], r["amount"], round(r["ratio"], 5), r["pct"], r.get("pos60"))
                              for r in rows if r["ratio"] >= KEEP_RATIO or r["amount"] >= KEEP_AMT])
        await db.commit()
    finally:
        await db.close()
    return {"got": len(rows), "total": len(codes), "hits": hits, "rows": {r["code"]: r for r in rows}}


async def latest(n: int = 12) -> dict | None:
    """最近一个存档日里达到提醒线的。"""
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM after_hours_day WHERE date = (SELECT MAX(date) FROM after_hours_day) ORDER BY ratio DESC")
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    if not rows:
        return None
    top = [r for r in rows if r["ratio"] >= RATIO and r["amount"] >= AMOUNT]
    return {"date": rows[0]["date"], "count": len(top), "line": RATIO, "top": top[:n]}
