"""多源人气榜: 同花顺 24 小时榜 + 同花顺 1 小时榜 + 东财人气榜, 按名次加权合成一个综合排名。

只陈述关注度本身(谁被看得多、30 分钟里谁的名次升得快), 不附方向判断。

- 每个源取前 100 名; 某只票在某个源上排第 r(共 N 名)记 1 - (r-1)/N 分, 不在榜上记 0;
  三个源按 WEIGHTS 加权求和, 再按最高分归一到 0~100。整个源没取到时, 剩下的源按原比例重新分配权重。
- 现价与涨跌幅取腾讯批量行情(东财 push2 常被限流, 不走它)。
- 交易日 9:30~15:00 每 5 分钟存一帧综合名次(popularity_snap), 用来算「30 分钟名次变化」:
  对比 20~45 分钟前最接近 30 分钟的那一帧; 盘后用当天最后一帧对比它 30 分钟前的一帧。
"""
from __future__ import annotations

import asyncio
import time
from datetime import datetime, timedelta, timezone

import requests

SOURCES = (  # (key, 名称, 权重)
    ("ths_day", "同花顺 24 小时", 0.45),
    ("em", "东财人气", 0.40),
    ("ths_hour", "同花顺 1 小时", 0.15),
)
WEIGHTS = {k: w for k, _, w in SOURCES}
TTL = 240                    # 秒; 比采样间隔短, 每帧都是新拉的
SNAP_EVERY = 5               # 分钟
KEEP_DAYS = 10
SURGE_MIN_UP = 10            # 30 分钟里名次至少升这么多才进飙升列表
_UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"
_cache: dict = {}


def now_cst() -> datetime:
    return datetime.now(timezone.utc) + timedelta(hours=8)


def _session() -> requests.Session:
    s = requests.Session()
    s.trust_env = False          # 国内源直连, 不走系统代理
    return s


def _code6(x) -> str:
    s = "".join(ch for ch in str(x or "") if ch.isdigit())
    return s[-6:] if len(s) >= 6 else ""


def fetch_ths(kind: str) -> list[dict]:
    """同花顺人气榜, kind = day(24 小时) | hour(1 小时)。"""
    r = _session().get("https://dq.10jqka.com.cn/fuyao/hot_list_data/out/hot_list/v1/stock",
                       params={"stock_type": "a", "type": kind, "list_type": "normal"},
                       headers={"User-Agent": _UA, "Referer": "https://eq.10jqka.com.cn/"}, timeout=8)
    out = []
    for i, it in enumerate(((r.json() or {}).get("data") or {}).get("stock_list") or []):
        c = _code6(it.get("code"))
        if not c:
            continue
        tag = it.get("tag") or {}
        out.append({"code": c, "name": str(it.get("name") or ""), "rank": int(it.get("order") or i + 1),
                    "concepts": [str(x) for x in (tag.get("concept_tag") or []) if x][:3],
                    "tag": str(tag.get("popularity_tag") or "")})
    return out


def fetch_em() -> list[dict]:
    """东财人气榜(只取名次, 行情另取)。"""
    s = _session()
    for _ in range(3):
        try:
            r = s.post("https://emappdata.eastmoney.com/stockrank/getAllCurrentList",
                       json={"appId": "appId01", "globalId": "786e4c21-70dc-435a-93bb-38",
                             "marketType": "", "pageNo": 1, "pageSize": 100},
                       headers={"User-Agent": _UA}, timeout=8)
            rows = (r.json() or {}).get("data") or []
            if rows:
                return [{"code": _code6(it.get("sc")), "rank": int(it.get("rk") or 0)}
                        for it in rows if _code6(it.get("sc")) and it.get("rk")]
        except Exception:  # noqa: BLE001
            time.sleep(0.3)
    return []


def _qq_symbol(c: str) -> str:
    if c[0] in "69":
        return "sh" + c
    if c[0] in "48" or c.startswith("92"):
        return "bj" + c
    return "sz" + c


def fetch_quotes(codes: list[str]) -> dict:
    """腾讯批量行情 → {code: {name, price, pct}}。"""
    out, s = {}, _session()
    for i in range(0, len(codes), 60):
        try:
            r = s.get("https://qt.gtimg.cn/q=" + ",".join(_qq_symbol(c) for c in codes[i:i + 60]),
                      headers={"User-Agent": _UA, "Referer": "https://gu.qq.com/"}, timeout=8)
        except Exception:  # noqa: BLE001
            continue
        for line in r.content.decode("gbk", "replace").split(";"):
            if "~" not in line:
                continue
            f = line.split('"', 1)[-1].split("~")
            if len(f) < 33 or not _code6(f[2]):
                continue
            try:
                out[_code6(f[2])] = {"name": f[1], "price": float(f[3]), "pct": float(f[32])}
            except ValueError:
                continue
    return out


def merge(lists: dict[str, list[dict]]) -> list[dict]:
    """{源 key: [{code, rank, ...}]} → 按综合分排序的列表。纯函数, 便于测试。"""
    got = {k: v for k, v in lists.items() if v and k in WEIGHTS}
    if not got:
        return []
    wsum = sum(WEIGHTS[k] for k in got)
    rows: dict[str, dict] = {}
    for k, items in got.items():
        n = max(it["rank"] for it in items)
        for it in items:
            r = rows.setdefault(it["code"], {"code": it["code"], "name": "", "ranks": {}, "concepts": [], "tag": "", "_raw": 0.0})
            r["ranks"][k] = it["rank"]
            r["_raw"] += WEIGHTS[k] / wsum * (1 - (it["rank"] - 1) / n)
            if it.get("name") and not r["name"]:
                r["name"] = it["name"]
            if it.get("concepts") and not r["concepts"]:
                r["concepts"] = it["concepts"]
            if k == "ths_day" and it.get("tag"):
                r["tag"] = it["tag"]
    top = max(r["_raw"] for r in rows.values()) or 1
    out = sorted(rows.values(), key=lambda r: (-r["_raw"], min(r["ranks"].values())))
    for i, r in enumerate(out, 1):
        r["rank"], r["score"], r["n_src"] = i, round(r.pop("_raw") / top * 100, 1), len(r["ranks"])
    return out


def build_sync() -> dict:
    lists, status = {}, {}
    for key, fn in (("ths_day", lambda: fetch_ths("day")), ("ths_hour", lambda: fetch_ths("hour")), ("em", fetch_em)):
        try:
            lists[key] = fn()
        except Exception as e:  # noqa: BLE001
            lists[key] = []
            status[key] = f"{type(e).__name__}"
        if not lists[key] and key not in status:
            status[key] = "空"
    rows = merge(lists)
    q = fetch_quotes([r["code"] for r in rows]) if rows else {}
    for r in rows:
        x = q.get(r["code"]) or {}
        r["name"] = r["name"] or x.get("name") or r["code"]
        r["price"], r["pct"] = x.get("price"), x.get("pct")
    return {"rows": rows, "as_of": now_cst().strftime("%Y-%m-%d %H:%M"),
            "sources": [{"key": k, "name": n, "weight": w, "ok": bool(lists.get(k)), "n": len(lists.get(k) or []),
                         "note": status.get(k, "")} for k, n, w in SOURCES]}


async def current(force: bool = False) -> dict:
    c = _cache.get("now")
    if c and not force and time.time() - c[1] < TTL:
        return c[0]
    d = await asyncio.to_thread(build_sync)
    if d["rows"]:
        _cache["now"] = (d, time.time())
    elif c:                       # 这次全没取到, 先用上一份
        return c[0]
    return d


# ── 盘中采样与 30 分钟名次变化 ─────────────────────────────

def _hm(m: int) -> str:
    return f"{m // 60:02d}:{m % 60:02d}"


def pick_base(times: list[str], now_hm: str) -> str | None:
    """在当天已有帧里挑对比基准: 20~45 分钟前里最接近 30 分钟前的; 没有就取比现在早至少 5 分钟的最早一帧。"""
    def mins(s):
        h, m = s.split(":")
        return int(h) * 60 + int(m)
    cur = mins(now_hm)
    win = [t for t in times if 20 <= cur - mins(t) <= 45]
    if win:
        return min(win, key=lambda t: abs(cur - mins(t) - 30))
    early = [t for t in times if cur - mins(t) >= 5]
    return min(early, key=mins) if early else None


def attach_change(rows: list[dict], base: dict[str, int] | None, base_hm: str | None) -> list[dict]:
    """给每行补 chg30(名次升了多少, 正数=升) / new30(基准帧里不在榜上); 返回飙升列表。"""
    if not base:
        return []
    surge = []
    for r in rows:
        old = base.get(r["code"])
        r["chg30"] = (old - r["rank"]) if old else None
        r["new30"] = old is None
        if (old and old - r["rank"] >= SURGE_MIN_UP) or (old is None and r["rank"] <= 50):
            surge.append(r)
    surge.sort(key=lambda r: (-(r["chg30"] if r["chg30"] is not None else 10 ** 6), r["rank"]))
    return surge


async def snapshot(d: dict, day: str, hm: str) -> None:
    from database import get_db
    db = await get_db()
    try:
        await db.executemany("INSERT OR REPLACE INTO popularity_snap (day, hm, code, rank, score) VALUES (?, ?, ?, ?, ?)",
                             [(day, hm, r["code"], r["rank"], r["score"]) for r in d["rows"][:200]])
        cut = (datetime.strptime(day, "%Y-%m-%d") - timedelta(days=KEEP_DAYS)).strftime("%Y-%m-%d")
        await db.execute("DELETE FROM popularity_snap WHERE day < ?", (cut,))
        await db.commit()
    finally:
        await db.close()


async def _base_frame(day: str, now_hm: str) -> tuple[str | None, dict]:
    from database import get_db
    db = await get_db()
    try:
        cur = await db.execute("SELECT DISTINCT hm FROM popularity_snap WHERE day = ? AND hm <= ? ORDER BY hm", (day, now_hm))
        times = [r[0] for r in await cur.fetchall()]
        if not times:
            return None, {}
        # 盘后(或停在某一帧之后): 以当天最后一帧为「现在」
        last = times[-1]
        ref = now_hm if now_hm <= "15:00" else last
        hm = pick_base(times, ref)
        if not hm:
            return None, {}
        cur = await db.execute("SELECT code, rank FROM popularity_snap WHERE day = ? AND hm = ?", (day, hm))
        return hm, {r[0]: int(r[1]) for r in await cur.fetchall()}
    finally:
        await db.close()


async def board(force: bool = False) -> dict:
    """综合榜 + 30 分钟名次变化。"""
    from services.market_data import _is_a_share_trading_day
    d = await current(force)
    rows = [dict(r) for r in d["rows"]]
    n = now_cst()
    day = n.strftime("%Y-%m-%d")
    surge, base_hm = [], None
    if _is_a_share_trading_day(n.date()):
        base_hm, base = await _base_frame(day, n.strftime("%H:%M"))
        surge = attach_change(rows, base, base_hm)
    return {**d, "rows": rows, "surge": surge[:30], "base_hm": base_hm}


async def popularity_loop():
    """交易日 9:30~15:00 每 5 分钟存一帧综合名次。"""
    from services.market_data import _is_a_share_trading_day
    while True:
        try:
            n = now_cst()
            t = n.hour * 60 + n.minute
            if _is_a_share_trading_day(n.date()) and 570 <= t <= 900 and t % SNAP_EVERY == 0:
                d = await current(force=True)
                if d["rows"]:
                    await snapshot(d, n.strftime("%Y-%m-%d"), _hm(t))
        except Exception as e:  # noqa: BLE001
            print(f"[popularity] 采样失败: {e}")
        await asyncio.sleep(60 - now_cst().second + 1)
