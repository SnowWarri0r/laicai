"""券商侧核对: 读券商快照(现金 + 持仓)、比对 licai 持仓、取当日成交 / 交割单的导入计划并按需写入。

三条本机命令都只从 config.py 读取(会被执行, 不进数据库):
  watch_cash_cmd    输出券商快照。可以只输出一个数(可用金额), 也可以输出 JSON:
                    {"cash": 10000.00, "positions": [{"code": "600000", "name": "...", "shares": 100}]}
                    给了 positions 就逐只核对持仓股数。
  watch_trades_cmd  `<cmd> plan` 输出当日成交里 licai 还没有的成交:
                    {"new": [{"trade_time": "09:31", "code", "name", "side": "B"|"S", "shares", "price", "amount"}], "skipped": 2}
                    `<cmd> apply` 把它们写进账本, 输出 {"added": n}。
  watch_jgd_cmd     `<cmd> plan` 输出交割单对账试算:
                    {"range": "20260101-20260114", "fee_fix": 3, "new": [{"date", "code", "name", "side", "shares"}], "review": ["..."]}
                    `<cmd> apply` 写入(补手续费、补漏录; 股数对不上的只列出不改)。
命令非零退出时 stderr 最后一行是原因; 退出码 3 表示券商客户端没开或主机连不上, 算常态。
"""
from __future__ import annotations

import asyncio
import json
import shlex

ABSENT = 3
_locks: dict = {}          # 券商命令都在同一个客户端里点页面导出, 一次只跑一条(按事件循环各一把, py3.9 的锁绑循环)


def _lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    if loop not in _locks:
        _locks.clear()
        _locks[loop] = asyncio.Lock()
    return _locks[loop]


async def run(cmd: str, *args: str, timeout: int = 120) -> tuple[object | None, str, int | None]:
    """跑命令 → (解析后的输出, 失败原因, 退出码)。输出是一个数就返回 float, 否则按 JSON 解析。"""
    async with _lock():
        return await _run(cmd, *args, timeout=timeout)


async def _run(cmd: str, *args: str, timeout: int) -> tuple[object | None, str, int | None]:
    p = None
    try:
        p = await asyncio.create_subprocess_exec(*shlex.split(cmd), *args, stdout=asyncio.subprocess.PIPE,
                                                 stderr=asyncio.subprocess.PIPE)
        out, err = await asyncio.wait_for(p.communicate(), timeout=timeout)
    except asyncio.TimeoutError:
        if p and p.returncode is None:
            p.kill()
        return None, f"命令 {timeout} 秒没返回(客户端界面卡住或无响应)", None
    except OSError as e:
        return None, f"命令跑不起来: {e}", None
    if p.returncode != 0:
        lines = [ln.strip() for ln in err.decode(errors="replace").splitlines() if ln.strip()]
        return None, (lines[-1] if lines else "")[:120] or f"命令退出码 {p.returncode}", p.returncode
    txt = out.decode(errors="replace").strip()
    try:
        return float(txt.replace(",", "")), "", 0
    except ValueError:
        pass
    try:
        return json.loads(txt.splitlines()[-1]), "", 0
    except (ValueError, IndexError):
        return None, f"命令输出既不是数字也不是 JSON: {txt[:40]!r}", 0


def as_snapshot(v) -> dict:
    """命令输出 → {"cash": float, "positions": {code: {"name", "shares"}} | None}。"""
    if isinstance(v, dict):
        pos = v.get("positions")
        return {"cash": float(v.get("cash") or 0),
                "positions": None if pos is None else {
                    str(p["code"]): {"name": p.get("name") or "", "shares": int(p.get("shares") or 0)} for p in pos}}
    return {"cash": float(v), "positions": None}


async def licai_positions(broker: str) -> dict:
    """licai 记在这家券商的场内持仓 {code: {"name", "shares"}}: A 股看 holdings(券商为空的也算),
    场内 ETF 看券商一致的基金资产。记在别家券商的不算。"""
    from database import get_db
    db = await get_db()
    try:
        cur = await db.execute("SELECT stock_code, stock_name, shares, broker FROM holdings WHERE shares > 0")
        rows = [dict(r) for r in await cur.fetchall()]
        cur = await db.execute("SELECT code, name, shares FROM external_assets WHERE asset_type = 'FUND' AND broker = ? "
                               "AND COALESCE(closed, 0) = 0 AND COALESCE(shares, 0) > 0", (broker,))
        etfs = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    out = {}
    for r in rows:
        code = str(r["stock_code"])
        if len(code) == 6 and code.isdigit() and (r.get("broker") or broker) == broker:
            out[code] = {"name": r.get("stock_name") or "", "shares": int(r["shares"])}
    for r in etfs:
        out[str(r["code"])] = {"name": r.get("name") or "", "shares": int(round(float(r["shares"])))}
    return out


def position_diffs(broker_pos: dict, licai_pos: dict) -> list[dict]:
    """股数不一致的票 [{code, name, broker, licai}], 按代码排。"""
    out = []
    for code in sorted(set(broker_pos) | set(licai_pos)):
        b = broker_pos.get(code, {}).get("shares", 0)
        lc = licai_pos.get(code, {}).get("shares", 0)
        if b != lc:
            name = broker_pos.get(code, {}).get("name") or licai_pos.get(code, {}).get("name") or ""
            out.append({"code": code, "name": name, "broker": b, "licai": lc})
    return out


def trade_net(new: list[dict]) -> dict:
    """待导入成交按代码的股数净变化(买正卖负)。"""
    net: dict[str, int] = {}
    for t in new:
        net[t["code"]] = net.get(t["code"], 0) + (1 if t["side"] == "B" else -1) * int(t["shares"])
    return net


def explained(diffs: list[dict], new: list[dict]) -> bool:
    """导入这些成交后每只票的股数都能对上。"""
    net = trade_net(new)
    return all(d["licai"] + net.get(d["code"], 0) == d["broker"] for d in diffs) and \
        all(any(d["code"] == c for d in diffs) for c, v in net.items() if v)


async def sync_cash(asset_id: int, value: float) -> None:
    from database import update_external_asset
    await update_external_asset(int(asset_id), manual_value=round(float(value), 2))
