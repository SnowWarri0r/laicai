"""盯盘员: 主动层的统一出口。各检测器只产出「发现」, 这里去重后写进 watch_finding,
页面顶部列出当天的发现, 问答 agent 经 get_watch_findings 读取。不推飞书。

发现 = {key, detector, code, name, level(info|warn), title, summary, body, evidence}。
title 是标的与事件, summary 是一句话结论(页面只显示这一句, body 是展开后的明细)。
key 是去重键(检测器 + 标的 + 状态), 同一 key 只记一次; 状态变了就换 key 记新的。

检测器:
  books_drift  账本与券商核对(services.broker_sync)。券商快照每天读成一次后当天复用(页面「重跑」会重读)。
               快照带持仓时逐只比股数: 对不上就取当日成交里 licai 缺的成交, 页面一键导入, 导入后现金按券商同步;
               股数都对、只有现金差时提醒同步现金。三条命令(watch_cash_cmd / watch_trades_cmd / watch_jgd_cmd)
               会被执行, 只放在本机 config.py, 不进数据库(导入备份能写 app_config)。对照的现金资产 id 由
               app_config.watch_cash_asset_id 给, 它的券商(broker, 没填用 platform)决定比哪家券商的持仓。命令失败(客户端没开)静默跳过。
  jgd_review   交割单核对: 每周一次(交易日 16:00 后), 试算近两周交割单 → 要补的手续费、漏录与股数对不上的,
               页面确认后写入(股数对不上的只列出不改)。
  risk_hits    A 股持仓与观察池的排雷命中数 ≥ 2 且比上一交易日多(插件 risk_flags, 收盘后的当日文件出来才跑)。
  fresh_buy    成交流水里新出现的 A 股买入 → 你历史上同类买入之后的结果(entry_review.mirror) + 排雷命中。
               水位记在 app_config.watch_last_action_id; 第一次运行只记水位不产出, 免得把旧流水全报一遍。
  tail_pull    A 股持仓与观察池尾盘 30 分钟(14:30 → 收盘)涨幅 ≥ 阈值且收盘未涨停/跌停。
  sealed_close A 股持仓与观察池收盘封住涨停(区分一字板)。这两个收盘后跑, 分时走 TDX(没启用就跳过),
               阈值与历史同类文案由插件 watch_events 给; 没装插件只给事实不给历史。
  unlock_soon  A 股持仓与观察池 5 个交易日内有限售解禁, 且占流通市值 ≥ 5%(event_calendar 的东财解禁表)。
  fund_est_miss 在持场外基金: 每个待公布净值日存最后一次回归估值(fund_est_log), 净值公布后与实际日涨幅比,
               偏差 ≥ max(3 倍该基金回归的历史日均误差, 0.3%) 记一条; 同一净值日的合成一条。
  fund_drop    在持基金(含场内 ETF): 最新净值日的跌幅落在这只基金近两年日涨幅最差 1%, 或近 5 个净值日累计跌幅
               落在近两年 5 日累计最差 2%; 同一净值日的合成一条。
观察池里的票(已持有的算持仓)标题前加「观察池」, 级别统一 info, 页面上排在持仓之后。
基金两项每天(含周末, QDII 的净值和美股收盘都会落在周末) 9:00~23:00 跑, 其余只在 A 股交易日跑。
  notice       A 股持仓与观察池的新公告: 标题命中 NOTICE_KEYS(减持/问询/立案/业绩预告/质押/重组…)的记下,
               交给 watch_dig 由模型判断值不值得读, 子 agent 读原文; 读出实质内容才显示(watch_dig.QUIET)。
               每 30 分钟扫一次, 只看第一次运行之后发布的(app_config.watch_notice_since)。
  redline      A 股持仓尾盘(14:30~14:57)已触发严重异常波动, 或现价离当天的严重异动红线不到 REDLINE_ROOM
               (按基准指数当天实际涨跌算, 见 services.abnormal_move); 状态变了(接近 → 越线)换 key 再记一条。
  vwap_break   A 股持仓盘中冲到分时均价线上方 ≥ min_peak 之后跌破(低于均价 margin、持续 hold_min 分钟, after 之后才算)。
               每只每天一次, 10:00~15:00 每分钟看一次(intraday_loop)。参数与历史同类文案由插件 watch_events.vwap_break 给。
  key_monitor  A 股持仓与观察池在交易所重点监控名单里(扩展数据源 key_monitors 能力, 没接就跳过): 每个监控期记一条,
               剩 ≤ KM_ENDING_DAYS 个交易日再记一条到期。
  etf_burst    几只宽基 ETF 的 5 分钟成交额合计达到前 10 日同时段均值 RATIO 倍(services.etf_burst), 9:40~14:57 每分钟看。
  note_check   个股档案里带结构化条件的结论(services.note_checks): 交易日 9:35~20:00 每 10 分钟用行情核对推翻 / 验证条件,
               命中记一条并写回档案条目(check_hit), 问答引用这条结论前先核对; 每个条件只记一次。
  market_ebb   全市场情绪帧差(services.market_ebb): 9:35~14:55 每 5 分钟拍一帧涨跌停盘面。与 15 分钟前比的退潮与回暖
               (跌停增减、炸板率升降、昨日连板股大跌 / 回封 / 深水翻红)每项每半小时至多一条; 跌停家数、炸板率、昨日涨停溢价的
               绝对水位首次越线每天一条; 地天板逐只一条; 主线(涨停最多的行业)约 1 小时内切换 ≥ 3 次每半小时至多一条。
  outcomes     不产生提醒: 15:10~15:25 给最近的提醒补事后走势(services.watch_outcome), 页面按检测器统计提醒之后的涨跌。
新记下的发现交给 watch_dig 判断要不要派子 agent 查原因, 查到补充挂在那条发现下(dig_status / dig_result)。
每次运行由 watch_health 记一笔; 检测器跳过时 raise Skip(原因), 页面与 agent 据此区分「没事」「跳过」「出错」。
"""
from __future__ import annotations

import asyncio
import json
from datetime import datetime
from zoneinfo import ZoneInfo

from database import get_db
from services.watch_health import Skip, alert, note

_CST = ZoneInfo("Asia/Shanghai")
CASH_TOL = 1.0          # 元; 券商与账本的现金差在这以内算对上
CASH_TIMEOUT = 120      # 秒; 读取命令可能要在交易客户端里点开页面再导出
CASH_TRIES = 3          # 每天最多真读几次(客户端没开不算); 读成一次当天就复用, 不再去动客户端
CASH_ABSENT = 3         # 读取命令以这个退出码表示「客户端没开 / 主机连不上」, 属于常态跳过
_cash_day: dict = {}

TOOL_GET = {
    "name": "get_watch_findings",
    "description": "取盯盘员记下的发现: 持仓与观察池的排雷命中、收盘事件、临近解禁, 基金估值与净值偏差大、基金净值跌幅超出常见范围, "
                   "账本与券商对不上、持仓与观察池的重要公告(读过原文的才列出)、持仓盘中冲高后跌破分时均价线、宽基 ETF 盘中爆量与全市场情绪退潮(跌停 / 炸板率 / 昨日连板股大跌短时骤增)、预约任务的结果等, 每条带事实、历史同类统计与数据截至日; "
                   "观察池的发现标题以「观察池」开头; dig_result 非空的是盯盘员事后派子 agent 查到的成因; "
                   "health_problems 是盯盘员自检发现的运行异常(检测器出错、该跑没跑、当日数据没生成), 非空时如实告诉用户哪些检查今天没做成。用户问'我持仓/自选有什么要注意的/盯盘员说了什么/盯盘员正常吗/账对上了吗'时用。date 留空=今天。",
    "input_schema": {"type": "object", "properties": {"date": {"type": "string", "description": "YYYY-MM-DD"}}},
}


def now_cst() -> datetime:
    return datetime.now(_CST)


def today() -> str:
    return now_cst().strftime("%Y-%m-%d")


async def record(findings: list[dict], date: str | None = None) -> list[dict]:
    """写入发现, 已有的 key 跳过。返回新写入的。"""
    date = date or today()
    fresh = []
    db = await get_db()
    try:
        for f in findings:
            cur = await db.execute(
                "INSERT OR IGNORE INTO watch_finding (key, date, detector, code, name, level, title, summary, body, evidence, created_at) "
                "VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (f["key"], date, f["detector"], f.get("code") or "", f.get("name") or "", f.get("level") or "info",
                 f["title"], f.get("summary") or "", f.get("body") or "", json.dumps(f.get("evidence") or {}, ensure_ascii=False),
                 now_cst().isoformat(timespec="seconds")))
            if cur.rowcount:
                fresh.append(f)
        await db.commit()
    finally:
        await db.close()
    return fresh


async def resolve(detector: str, date: str, keep_key: str = "") -> int:
    """把某检测器当天的发现标为已收起(状态被新的取代, 或问题已消失)。keep_key 那条保留。"""
    db = await get_db()
    try:
        cur = await db.execute("UPDATE watch_finding SET dismissed = 1 WHERE detector = ? AND date = ? AND key <> ? AND dismissed = 0",
                               (detector, date, keep_key))
        await db.commit()
        return cur.rowcount
    finally:
        await db.close()


async def dismiss(finding_id: int) -> bool:
    db = await get_db()
    try:
        cur = await db.execute("UPDATE watch_finding SET dismissed = 1 WHERE id = ?", (finding_id,))
        await db.commit()
        return cur.rowcount > 0
    finally:
        await db.close()


async def list_findings(date: str | None = None, include_dismissed: bool = False) -> dict:
    date = date or today()
    db = await get_db()
    try:
        sql = "SELECT * FROM watch_finding WHERE date = ?" + ("" if include_dismissed else " AND dismissed = 0") + " ORDER BY id"
        cur = await db.execute(sql, (date,))
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    from services.watch_dig import DIGGABLE, hidden
    rows = [r for r in rows if not hidden(r)]
    for r in rows:
        r["evidence"] = json.loads(r.get("evidence") or "{}")
        r["dismissed"] = bool(r.get("dismissed"))
        r["diggable"] = r["detector"] in DIGGABLE
        if r.get("dig_status") != "done":       # 只有查到补充的才给正文; 没补充的不出声
            r["dig_result"] = ""
    rows.sort(key=lambda r: r["evidence"].get("scope") == "watchlist")      # 持仓的在前, 各自按写入顺序
    try:
        from services.watch_outcome import for_findings
        oc = await for_findings([r["id"] for r in rows])
        for r in rows:
            r["outcome"] = oc.get(r["id"])
    except Exception as e:  # noqa: BLE001
        print(f"[watcher] 读提醒事后走势失败: {e}")
    out = {"date": date, "items": rows}
    if date == today():
        from services.watch_health import status
        out["health_problems"] = (await status())["problems"]
    return out


# ---------------- 检测器 ----------------
async def _broker_cash_run(cmd: str) -> tuple[object | None, str, int | None]:
    """读券商快照 → (一个数或 JSON, 读不到的原因, 退出码), 见 services.broker_sync.run。"""
    from services import broker_sync
    return await broker_sync.run(cmd, timeout=CASH_TIMEOUT)


def drift_finding(broker: float, book: float, asset_name: str, date: str, positions_ok: bool = False) -> dict | None:
    """券商可用金额 vs 账本现金 → 发现; 对得上返回 None。key 带券商金额, 金额再变就是新状态。"""
    diff = broker - book
    if abs(diff) < CASH_TOL:
        return None
    return {"key": f"books_drift::{date}::{broker:.2f}", "detector": "books_drift", "level": "warn",
            "title": f"{asset_name}和券商对不上",
            "summary": f"相差 {diff:+,.2f} 元; " + ("持仓股数都对得上, 多半是现金没同步或有银证转账" if positions_ok
                                                   else "可能有成交还没录, 或现金没同步"),
            "body": f"券商可用金额 {broker:,.2f} / licai 记的 {book:,.2f}, 相差 {diff:+,.2f}",
            "evidence": {"broker": broker, "book": book, "diff": round(diff, 2), "action": "sync_cash"}}


def _trade_line(t: dict) -> str:
    side = "买入" if t["side"] == "B" else "卖出"
    return f"{t.get('trade_time') or ''} {side} {t.get('name') or t['code']} {t['shares']} 股 @ {float(t['price']):.3f}".strip()


def position_finding(diffs: list[dict], plan: dict | None, plan_why: str, broker_name: str, date: str) -> dict:
    """持仓股数对不上 → 发现; plan = 当日成交里 licai 缺的成交(读不到为 None)。"""
    from services.broker_sync import explained
    names = "、".join(d["name"] or d["code"] for d in diffs[:3]) + (f" 等 {len(diffs)} 只" if len(diffs) > 3 else "")
    new = (plan or {}).get("new") or []
    if new and explained(diffs, new):
        summary = f"今天有 {len(new)} 笔成交还没录, 导入后股数都能对上"
    elif new:
        summary = f"今天有 {len(new)} 笔成交还没录; 导入后仍有票对不上, 可能有更早的漏录, 周交割单核对会列出"
    elif plan is not None:
        summary = "今天的成交都录了, 差异来自更早的漏录或别家券商的单, 周交割单核对会列出"
    else:
        summary = f"没读到当日成交({plan_why}), 先看下面的股数差"
    body = "\n".join([f"{d['name'] or d['code']} {d['code']}: 券商 {d['broker']} 股 / licai {d['licai']} 股" for d in diffs]
                     + (["", "licai 还没录的成交:"] + [_trade_line(t) for t in new] if new else []))
    sig = ",".join(f"{d['code']}:{d['broker']}:{d['licai']}" for d in diffs) + f"#{len(new)}"
    return {"key": f"books_drift::{date}::pos::{sig}", "detector": "books_drift", "level": "warn",
            "title": f"{broker_name}持仓和 licai 对不上: {names}", "summary": summary, "body": body,
            "evidence": {"diffs": diffs, "new": new, "action": "import_trades" if new else ""}}


async def _trades_plan(c: dict) -> tuple[dict | None, str]:
    """当日成交里 licai 缺的成交; 同一份券商快照只读一次。"""
    from config import config
    from services import broker_sync
    if "plan" in c:
        return c["plan"], c["plan_why"]
    cmd = getattr(config, "watch_trades_cmd", "")
    if not cmd:
        plan, why = None, "没配置读当日成交的命令"
    else:
        v, why, _code = await broker_sync.run(cmd, "plan", timeout=300)
        plan = v if isinstance(v, dict) else None
        why = why or ("" if plan is not None else "当日成交命令输出不对")
    c.update(plan=plan, plan_why=why)
    return plan, why


async def check_books_drift() -> dict | None:
    from config import config
    from database import get_config, get_external_asset
    from services import broker_sync
    cmd, aid = getattr(config, "watch_cash_cmd", ""), await get_config("watch_cash_asset_id")
    if not cmd or not aid:
        raise Skip("没配置读券商快照的命令或对照的现金资产", expected=True)
    asset = await get_external_asset(int(aid))
    if not asset:
        raise Skip(f"对照的现金资产 #{aid} 不存在")
    date = today()
    c = _cash_day
    if c.get("date") != date:
        c.clear()
        c.update(date=date, value=None, at="", tries=0, why="")
    if c["value"] is None:
        if c["tries"] >= CASH_TRIES:
            raise Skip(f"今天试了 {c['tries']} 次都没读到券商可用金额: {c['why']}")
        got, why, code = await _broker_cash_run(cmd)
        if got is None:
            if code == CASH_ABSENT:
                raise Skip(f"读不到券商可用金额: {why}", expected=True)
            c["tries"] += 1
            c["why"] = why
            raise Skip(f"读不到券商可用金额: {why}")
        c.update(value=got, at=now_cst().strftime("%H:%M"))
        c.pop("plan", None)
    snap = broker_sync.as_snapshot(c["value"])
    broker, book = snap["cash"], float(asset.get("manual_value") or 0)
    f = None
    if snap["positions"] is not None:
        bname = asset.get("broker") or asset.get("platform") or ""
        diffs = broker_sync.position_diffs(snap["positions"], await broker_sync.licai_positions(bname))
        note(f"券商 {len(snap['positions'])} 只 / 股数不一致 {len(diffs)} 只({c['at']} 读)")
        if diffs:
            plan, why = await _trades_plan(c)
            f = position_finding(diffs, plan, why, (bname or "券商").removesuffix("证券"), date)
    note(f"券商现金 {broker:,.2f}({c['at']} 读) / 账本 {book:,.2f}")
    if f is None:
        f = drift_finding(broker, book, asset.get("name") or "现金", date, positions_ok=snap["positions"] is not None)
    await resolve("books_drift", date, keep_key=f["key"] if f else "")
    if f:
        await record([f], date)
    return f


def jgd_finding(r: dict, date: str) -> dict | None:
    """交割单试算 → 发现; 没有要补的返回 None。"""
    fee, new, review = int(r.get("fee_fix") or 0), r.get("new") or [], r.get("review") or []
    if not (fee or new or review):
        return None
    rng = str(r.get("range") or "")
    parts = [f"补手续费 {fee} 组" if fee else "", f"漏录 {len(new)} 组" if new else "", f"股数对不上 {len(review)} 项" if review else ""]
    lines = [f"{t['date']} {'买入' if t['side'] == 'B' else '卖出'} {t.get('name') or t['code']} {t['shares']} 股" for t in new]
    body = "\n".join((["漏录(写入时补上):"] + lines if lines else [])
                     + (["", "股数对不上(只列出, 不改):"] + review if review else [])
                     + (["", f"另有 {fee} 组按交割单补实际手续费(当日成交导入时是估算)"] if fee else []))
    return {"key": f"jgd_review::{date}::{rng}::{fee}:{len(new)}:{len(review)}", "detector": "jgd_review",
            "level": "warn" if new or review else "info",
            "title": f"交割单核对 {rng[4:6]}-{rng[6:8]}~{rng[13:15]}-{rng[15:17]}" if len(rng) == 17 else "交割单核对",
            "summary": " · ".join(p for p in parts if p),
            "body": body.strip(), "evidence": {**r, "action": "apply_jgd" if fee or new else ""}}


JGD_EVERY_DAYS = 7
_jgd_day: dict = {}


async def check_jgd_review() -> dict | None:
    from config import config
    from database import get_config, set_config
    from services import broker_sync
    cmd = getattr(config, "watch_jgd_cmd", "")
    if not cmd:
        raise Skip("没配置读交割单的命令", expected=True)
    date = today()
    last = await get_config("watch_jgd_last") or ""
    if last and (datetime.fromisoformat(date) - datetime.fromisoformat(last)).days < JGD_EVERY_DAYS:
        raise Skip(f"每周一次, 上次 {last}", expected=True)
    if _jgd_day.get("date") != date:
        _jgd_day.clear()
        _jgd_day.update(date=date, tries=0)
    if _jgd_day["tries"] >= 2:
        raise Skip(f"今天试了 {_jgd_day['tries']} 次都没读到交割单")
    r, why, code = await broker_sync.run(cmd, "plan", timeout=600)
    if not isinstance(r, dict):
        if code == broker_sync.ABSENT:
            raise Skip(f"读不到交割单: {why}", expected=True)
        _jgd_day["tries"] += 1
        raise Skip(f"读不到交割单: {why or '输出不对'}")
    await set_config("watch_jgd_last", date)
    f = jgd_finding(r, date)
    note(f"{r.get('range', '')}: 补费 {r.get('fee_fix', 0)} / 漏录 {len(r.get('new') or [])} / 挂起 {len(r.get('review') or [])}")
    await resolve("jgd_review", date, keep_key=f["key"] if f else "")
    if f:
        await record([f], date)
    return f


async def act(finding_id: int) -> dict:
    """执行提醒上的操作 → {"ok", "message"}: import_trades 导入当日成交并按券商同步现金; sync_cash 按券商同步现金;
    apply_jgd 按交割单补手续费与漏录。做完重跑对应检查, 新状态照常记成发现。"""
    from config import config
    from database import get_config
    from services import broker_sync, watch_health
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM watch_finding WHERE id = ?", (finding_id,))
        row = await cur.fetchone()
    finally:
        await db.close()
    if not row:
        return {"error": "没有这条发现"}
    ev = json.loads(row["evidence"] or "{}")
    action = ev.get("action") or ""
    aid = await get_config("watch_cash_asset_id")
    if action == "import_trades":
        r, why, _ = await broker_sync.run(getattr(config, "watch_trades_cmd", ""), "apply", timeout=600)
        if not isinstance(r, dict):
            return {"ok": False, "message": f"导入失败: {why}"}
        _cash_day.pop("plan", None)
        snap = broker_sync.as_snapshot(_cash_day["value"]) if _cash_day.get("value") is not None else None
        msg = f"导入 {r.get('added', 0)} 笔"
        if snap and snap["positions"] is not None and aid:
            left = broker_sync.position_diffs(snap["positions"], await broker_sync.licai_positions(
                (await _cash_asset_broker(int(aid)))))
            if not left:
                await broker_sync.sync_cash(int(aid), snap["cash"])
                msg += f", 股数都对上了, 现金按券商同步为 {snap['cash']:,.2f}"
            else:
                msg += f", 仍有 {len(left)} 只对不上"
        await watch_health.run_tracked("books_drift", check_books_drift)
        return {"ok": True, "message": msg}
    if action == "sync_cash":
        if not aid:
            return {"ok": False, "message": "没配置对照的现金资产"}
        await broker_sync.sync_cash(int(aid), float(ev["broker"]))
        await watch_health.run_tracked("books_drift", check_books_drift)
        return {"ok": True, "message": f"现金已按券商同步为 {float(ev['broker']):,.2f}"}
    if action == "apply_jgd":
        r, why, _ = await broker_sync.run(getattr(config, "watch_jgd_cmd", ""), "apply", timeout=900)
        if not isinstance(r, dict):
            return {"ok": False, "message": f"写入失败: {why}"}
        await resolve("jgd_review", row["date"])
        return {"ok": True, "message": f"补手续费 {r.get('fee_fix', 0)} 组, 补漏录 {len(r.get('new') or [])} 组"
                + (f"; {len(r.get('review') or [])} 项股数对不上没动" if r.get("review") else "")}
    return {"ok": False, "message": "这条提醒没有可执行的操作"}


async def _cash_asset_broker(aid: int) -> str:
    from database import get_external_asset
    a = (await get_external_asset(aid)) or {}
    return a.get("broker") or a.get("platform") or ""


# ---------------- 排雷命中 ----------------
def _count_line(cat: dict, k: int) -> str:
    st = ((cat.get("by_count") or {}).get("post") or {}).get(str(min(k, 3)))
    if not st:
        return ""
    return (f"历史同类(2019 起, 命中 {min(k, 3)} 项): 之后 20 日相对全池 {st['ex20'] * 100:+.1f}%, "
            f"跌超同期 15% 的占 {st['bad'] * 100:.0f}%")


def _labels(cat: dict, flags: list[str]) -> str:
    names = (cat.get("flags") or {})
    return " · ".join((names.get(f) or {}).get("label", f) for f in flags)


def _lhb_note(rf: dict, date: str) -> str:
    t = rf.get("lhb_through")
    return f"(龙虎榜截至 {t[5:]})" if t and t < date else ""


def risk_findings(held: dict, rf: dict, date: str) -> list[dict]:
    """held: {6位代码: 名称}; rf: 插件 risk_flags 的返回。命中 ≥ 2 且比上一份多 → 发现。"""
    if rf.get("stale") or rf.get("date") != date:
        return []
    cat, out = rf.get("catalog") or {}, []
    for code, name in held.items():
        now, prev = rf["flags"].get(code) or [], rf.get("prev_flags", {}).get(code) or []
        if len(now) < 2 or len(now) <= len(prev):
            continue
        body = [f"命中: {_labels(cat, now)}", _count_line(cat, len(now)), f"数据截至 {date[5:]} 收盘" + _lhb_note(rf, date)]
        st = ((cat.get("by_count") or {}).get("post") or {}).get(str(min(len(now), 3))) or {}
        out.append({"key": f"risk_hits::{code}::{date}", "detector": "risk_hits", "code": code, "name": name, "level": "warn",
                    "title": f"{name} 排雷命中 {len(now)} 项" + (f"(前一交易日 {len(prev)} 项)" if rf.get("prev_date") else ""),
                    "summary": _labels(cat, now) + (f"; 历史同类 20 日相对全池 {st['ex20'] * 100:+.1f}%, 跌超 15% 的占 {st['bad'] * 100:.0f}%"
                                                    if st else ""),
                    "body": "\n".join(x for x in body if x), "evidence": {"hits": now, "prev_hits": prev, "data_date": date}})
    return out


async def _held_a_shares() -> dict:
    from api.portfolio_routes import list_holdings
    from services.market_data import split_stock_code
    return {h.stock_code: h.stock_name or h.stock_code for h in await list_holdings()
            if h.shares and split_stock_code(h.stock_code)[0] == "A"}


async def _watched_a_shares(held: dict) -> dict:
    """观察池里的 A 股, 去掉已持有的: {6位代码: 名称}。"""
    from database import list_watchlist
    from services.market_data import split_stock_code
    return {w["code"]: w.get("name") or w["code"] for w in await list_watchlist()
            if w["code"] not in held and split_stock_code(w["code"])[0] == "A"}


def as_watchlist(findings: list[dict]) -> list[dict]:
    """观察池的发现: 标题前加「观察池」, 级别降为 info(不是自己的仓位)。"""
    return [{**f, "title": f"观察池 {f['title']}", "level": "info",
             "evidence": {**(f.get("evidence") or {}), "scope": "watchlist"}} for f in findings]


async def check_risk_hits() -> list[dict]:
    from services import analyzers
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    if not held and not watched:
        raise Skip("没有 A 股持仓, 观察池也没有 A 股", expected=True)
    date = today()
    rf = analyzers.risk_flags_all(list(held) + list(watched))
    if rf.get("stale") or rf.get("date") != date:
        raise Skip(f"当日排雷标记还没生成(最新一份 {rf.get('date') or '无'}), 私仓收盘任务可能没跑")
    lhb = rf.get("lhb_through")
    note(f"标记 {date}, 龙虎榜截至 {lhb or '无'}")
    if lhb and _trading_days_until(lhb, date) > 1:
        alert(f"龙虎榜数据截至 {lhb}, 落后 {_trading_days_until(lhb, date)} 个交易日, 20:30 的龙虎榜采集可能没跑")
    return await record(risk_findings(held, rf, date) + as_watchlist(risk_findings(watched, rf, date)), date)


# ---------------- 新买入对照 ----------------
_MIRROR_SKIP = ("买入价相对前一日收盘",)       # mirror 这一项用查询时的实时价, 同步晚于成交时不代表这笔买入


def fresh_buy_finding(acts: list[dict], name: str, mirror: dict, rf: dict) -> dict:
    """acts: 同一只票同一天的买入流水(分几单买的合成一条); mirror: entry_review.mirror 的返回; rf: risk_flags 的返回。"""
    act = acts[0]
    code = act["stock_code"]
    lines = [f"{act['trade_date'][5:]} 买入 " + " / ".join(f"{a['shares']:g} 股 @{a['price']:g}" for a in acts)]
    ms = [m for m in (mirror.get("matches") or []) if m.get("dim") not in _MIRROR_SKIP and m.get("n_done")]
    if ms:
        lines.append("你历史上同类买入之后 20 个交易日(只看自己的记录):")
        for m in ms:
            rel, win = ("相对中证1000", "跑赢") if "超额" in (m.get("metric") or "") else ("平均", "赚钱")
            lines.append(f"· {m['dim']} {m['label']}: {m['n_done']} 次, {rel} {m['mean20_pct']:+.1f}%, {win} {m['win20'] * 100:.0f}%")
    hits = [] if rf.get("stale") else (rf.get("flags") or {}).get(code) or []
    cat = rf.get("catalog") or {}
    if not rf.get("stale") and (rf.get("in_pool") or {}).get(code):
        lines.append(f"排雷命中 {len(hits)} 项" + (f": {_labels(cat, hits)}" if hits else "")
                     + f"(数据截至 {rf['date'][5:]} 收盘{_lhb_note(rf, rf['date']).replace('(', ', ').rstrip(')')})")
        if hits:
            lines.append(_count_line(cat, len(hits)))
    means = [m["mean20_pct"] for m in ms]
    summary = "; ".join(x for x in (
        (f"你同类买入之后 20 日平均 {min(means):+.1f}%" + (f" ~ {max(means):+.1f}%" if len(means) > 1 else "")) if means else "",
        (f"排雷命中 {len(hits)} 项" if hits else "") if not rf.get("stale") else "") if x)
    return {"key": f"fresh_buy::{code}::{act['trade_date']}::{','.join(str(a['id']) for a in acts)}", "summary": summary,
            "detector": "fresh_buy", "code": code, "name": name,
            "level": "warn" if len(hits) >= 2 else "info", "title": f"新买入 {name}",
            "body": "\n".join(x for x in lines if x),
            "evidence": {"action_ids": [a["id"] for a in acts], "hits": hits, "mirror_total": mirror.get("total")}}


async def check_fresh_buys() -> list[dict]:
    from database import get_config, set_config
    from services import analyzers
    from services.entry_review import mirror
    from services.market_data import split_stock_code
    db = await get_db()
    try:
        last = await get_config("watch_last_action_id")
        cur = await db.execute("SELECT COALESCE(MAX(id), 0) FROM position_actions")
        top = (await cur.fetchone())[0]
        if last is None:
            await set_config("watch_last_action_id", str(top))
            raise Skip("第一次运行, 只记水位", expected=True)
        cur = await db.execute("SELECT id, stock_code, action_type, shares, price, trade_date FROM position_actions "
                               "WHERE id > ? AND action_type IN ('BUY', 'ADD') ORDER BY id", (int(last),))
        acts = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    acts = [a for a in acts if split_stock_code(a["stock_code"])[0] == "A" and (a.get("trade_date") or "") >= _days_ago(7)]
    out = []
    if acts:
        held = await _held_a_shares()
        rf = analyzers.risk_flags_all([a["stock_code"] for a in acts])
        groups: dict = {}
        for a in acts:
            groups.setdefault((a["stock_code"], a["trade_date"]), []).append(a)
        for (code, day), g in groups.items():
            g = await _day_buys(code, day) or g          # 当天这只票的全部买入, 不只水位之后的
            try:
                m = await mirror(code)
            except Exception as e:  # noqa: BLE001
                print(f"[watcher] mirror {code} 失败: {e}")
                m = {}
            f = fresh_buy_finding(g, held.get(code) or code, m, rf)
            await _supersede_buy(code, day, f["key"])
            out.append(f)
    fresh = await record(out) if out else []
    await set_config("watch_last_action_id", str(top))
    return fresh


# ---------------- 收盘事件: 尾盘拉升 / 收盘封板 ----------------
def close_findings(code: str, name: str, pts: list[dict], q: dict, lim_pct: float, ev: dict, date: str) -> list[dict]:
    """pts: 当日分时 [{time: "HH:MM", price}]; q: 实时行情(收盘后 = 收盘价) {price, prev_close, open, low}。"""
    pc, close = q.get("prev_close"), q.get("price")
    if not pc or not close:
        return []
    up = round(pc * (1 + lim_pct / 100) + 1e-9, 2)
    dn = round(pc * (1 - lim_pct / 100) + 1e-9, 2)
    sealed, floored = close >= up - 0.005, close <= dn + 0.005
    out = []
    if sealed:
        yizi = (q.get("open") or 0) >= up - 0.005 and (q.get("low") or 0) >= up - 0.005
        lines = ((ev.get("sealed_close") or {}).get("yizi" if yizi else "normal")) or []
        out.append({"key": f"sealed_close::{code}::{date}", "detector": "sealed_close", "code": code, "name": name,
                    "level": "info", "title": f"{name} 收盘封住涨停" + ("(一字板)" if yizi else ""),
                    "summary": (lines[0] if lines else f"收盘 {close:g}, 涨停价 {up:g}"),
                    "body": "\n".join([f"收盘 {close:g}, 涨停价 {up:g}"] + lines),
                    "evidence": {"close": close, "limit": up, "yizi": yizi}})
        return out
    before = [p for p in pts if p.get("price") and p.get("time", "") <= "14:30"]
    if floored or not before:
        return out
    p1430 = before[-1]["price"]
    tail = close / p1430 - 1
    thr = (ev.get("tail_pull") or {}).get("min_tail30", 0.02)
    if tail >= thr:
        out.append({"key": f"tail_pull::{code}::{date}", "detector": "tail_pull", "code": code, "name": name,
                    "level": "warn", "title": f"{name} 尾盘 30 分钟 {tail * 100:+.1f}%",
                    "summary": (((ev.get("tail_pull") or {}).get("lines") or [f"14:30 {p1430:g} → 收盘 {close:g}"])[0]),
                    "body": "\n".join([f"14:30 {p1430:g} → 收盘 {close:g}"] + ((ev.get("tail_pull") or {}).get("lines") or [])),
                    "evidence": {"p1430": p1430, "close": close, "tail30": round(tail, 4)}})
    return out


async def check_close_events() -> list[dict]:
    import services.tdx_client as tdx
    from services import analyzers
    from services.market_data import get_realtime_quotes
    from services.market_review import _limit_pct
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到分时", expected=True)
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    if not held and not watched:
        raise Skip("没有 A 股持仓, 观察池也没有 A 股", expected=True)
    date = today()
    quotes = await get_realtime_quotes(list(held) + list(watched))
    ev = analyzers.watch_events_all()
    out, got = [], 0
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            m = await tdx.minute(code)
            if not m or str(m.get("date") or "").replace("-", "") != date.replace("-", ""):
                continue
            got += 1
            out += wrap(close_findings(code, name, m.get("points") or [], quotes.get(code) or {}, _limit_pct(code, name), ev, date))
    total = len(held) + len(watched)
    if not got:
        raise Skip(f"TDX 分时没有今天的数据(查了 {total} 只)")
    note(f"分时 {got}/{total} 只")
    if got < total:
        alert(f"{total - got} 只拿不到今天的 TDX 分时")
    return await record(out, date) if out else []


# ---------------- 尾盘严重异动红线 ----------------
REDLINE_ROOM = 0.03


def redline_finding(code: str, name: str, r: dict, date: str) -> dict | None:
    """abnormal_move.compute 的结果 → 发现; 离红线还远返回 None。"""
    t = (r or {}).get("today") or {}
    room, hit = t.get("room"), t.get("triggered") or []
    if not hit and (room is None or room > REDLINE_ROOM):
        return None
    sv = r["severe"]
    facts = (f"10 日偏离 {sv['d10'] * 100:+.1f}%(红线 +100%), 30 日偏离 {sv['d30'] * 100:+.1f}%(红线 +200%), "
             f"10 日内同向普通异动 {r['ordinary']['recent_up']} 次(上限 {r['ordinary']['limit']}), 基准 {r['index_name']}")
    if hit:
        state, level = "hit", "warn"
        summary = f"按现价已触发严重异常波动({'、'.join(hit)})"
    else:
        state, level = "near", "info"
        summary = f"现价离严重异动红线还差 {room * 100:.1f}%(临界约 {t['cap']}, {t['binding']})"
    return {"key": f"redline::{code}::{date}::{state}", "detector": "redline", "code": code, "name": name,
            "level": level, "title": f"{name} 尾盘接近严重异动红线" if state == "near" else f"{name} 尾盘已触严重异动红线",
            "summary": summary,
            "body": f"{summary}。{facts}。临界价按基准指数当前涨跌计算, 指数尾盘变动会让它同向移动; 以交易所公告为准。",
            "evidence": {"today": t, "severe": sv, "recent_up": r["ordinary"]["recent_up"], "as_of": r.get("as_of")}}


async def check_redline() -> list[dict]:
    import services.tdx_client as tdx
    from services import abnormal_move as am
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到 K 线", expected=True)
    held = {c: n for c, n in (await _held_a_shares()).items() if am.board_of(c[-6:])}
    if not held:
        raise Skip("没有沪深北 A 股个股持仓", expected=True)
    date, out, got = today(), [], 0
    for code, name in held.items():
        r = await am.get(code, live_day=date)
        if not r or r.get("as_of") != date:
            continue
        got += 1
        f = redline_finding(code, name, r, date)
        if f:
            out.append(f)
    if not got:
        raise Skip(f"拿不到今天的 K 线(查了 {len(held)} 只)")
    note(f"持仓 {got}/{len(held)} 只, 接近或越线 {len(out)} 只")
    return await record(out, date) if out else []


# ---------------- 临近解禁 ----------------
UNLOCK_DAYS, UNLOCK_MIN_PCT = 5, 5.0


def _trading_days_until(day: str, today_: str) -> int:
    """today_ 之后到 day(含)有几个 A 股交易日; day 就是今天 → 0。"""
    from datetime import date, timedelta
    from services.market_data import _is_a_share_trading_day
    d, end, n = date.fromisoformat(today_), date.fromisoformat(day), 0
    while d < end:
        d += timedelta(days=1)
        n += _is_a_share_trading_day(d)
    return n


def unlock_findings(code: str, name: str, events: list[dict], today_: str) -> list[dict]:
    """events: event_calendar._stock_events_sync 的返回。"""
    out = []
    for e in events:
        pct = e.get("pct")
        if e.get("type") != "解禁" or pct is None or pct < UNLOCK_MIN_PCT or e["date"] < today_:
            continue
        n = _trading_days_until(e["date"], today_)
        if n > UNLOCK_DAYS:
            continue
        out.append({"key": f"unlock_soon::{code}::{e['date']}", "detector": "unlock_soon", "code": code, "name": name,
                    "level": "warn", "title": f"{name} {e['date'][5:]} 限售解禁, 占流通市值 {pct:.1f}%",
                    "summary": ("就在今天" if n == 0 else f"还有 {n} 个交易日") + f" · {e.get('detail') or '限售股'}".split(",")[0],
                    "body": f"{e.get('detail') or '限售股'}; " + ("就在今天" if n == 0 else f"还有 {n} 个交易日")
                            + "\n数据: 东财限售解禁表, 以公司公告为准",
                    "evidence": {"date": e["date"], "pct": pct, "trading_days": n}})
    return out


async def check_unlocks() -> list[dict]:
    from services.event_calendar import _stock_events_sync
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    date, out = today(), []
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            evs = await asyncio.to_thread(_stock_events_sync, code)          # 12 小时缓存
            out += wrap(unlock_findings(code, name, evs, date))
    return await record(out, date) if out else []


# ---------------- 基金: 估值偏差 / 净值异常下跌 ----------------
EST_MISS_K, EST_MISS_FLOOR = 3.0, 0.3
DROP_Q1, DROP_Q5, DROP_MIN_N, DROP_YEARS_N = 0.01, 0.02, 250, 500
_nav_cache: dict = {}            # code → (取数时刻, {日期: 日涨幅%})


async def _held_funds() -> list[dict]:
    """在持的基金, 行情与估值和页面同一条链路: [{code, name, quote}]。"""
    from api.assets_routes import _enrich
    from database import list_external_assets
    rows = [r for r in await list_external_assets() if (r.get("asset_type") or "").upper() == "FUND" and r.get("code")
            and (float(r.get("shares") or 0) > 0 or float(r.get("pending_amount") or 0) > 0)]
    return [{"code": a["code"], "name": a.get("name") or a["code"], "quote": a.get("quote") or {}}
            for a in await asyncio.gather(*[_enrich(r) for r in rows]) if float(a.get("shares") or 0) > 0]


async def log_fund_estimates(funds: list[dict]) -> None:
    """只差一个净值日的估值存下来(同一天以最后一次为准, 公布后不再改); 已公布的填上实际涨跌。"""
    db = await get_db()
    try:
        for f in funds:
            q, est = f["quote"], f["quote"].get("model_est") or {}
            if est.get("days") == 1 and est.get("through"):
                await db.execute(
                    "INSERT INTO fund_est_log (code, nav_date, name, est_pct, mae, top10_pct, logged_at) VALUES (?,?,?,?,?,?,?) "
                    "ON CONFLICT(code, nav_date) DO UPDATE SET name = excluded.name, est_pct = excluded.est_pct, mae = excluded.mae, "
                    "top10_pct = excluded.top10_pct, logged_at = excluded.logged_at WHERE fund_est_log.actual_pct IS NULL",
                    (f["code"], est["through"], f["name"], float(est["pct"]), est.get("mae"), q.get("proxy_top10_pct"),
                     now_cst().isoformat(timespec="seconds")))
            nd, chg = str(q.get("nav_date") or "")[:10], q.get("change_pct")
            if nd and chg is not None:
                await db.execute("UPDATE fund_est_log SET actual_pct = ? WHERE code = ? AND nav_date = ? AND actual_pct IS NULL",
                                 (float(chg), f["code"], nd))
        await db.commit()
    finally:
        await db.close()


_FUND_NOISE = ("(QDII)", "（QDII）", "QDII", "人民币", "发起式", "联接", "混合", "股票", "指数", "债券", "精选")


def short_fund_name(name: str) -> str:
    """基金全称 → 页面用的短名: 去掉类型与币种字样, 保留份额类别(A/C)。"""
    n = name or ""
    for w in _FUND_NOISE:
        n = n.replace(w, "")
    return n.strip() or name


def _merge_classes(items: list[tuple]) -> list[tuple]:
    """[(全称, 比较键, 值)] → [(短名, 值)]: 同一只基金的 A/C 份额数字一样时合成一行(短名写成 xxA/C)。"""
    import re
    out: dict = {}
    for name, key, val in items:
        sn = short_fund_name(name)
        m = re.match(r"(.*?)([A-Z])$", sn)
        base, cls = (m.group(1), m.group(2)) if m else (sn, "")
        k = (base, key)
        if k in out:
            out[k][0].append(cls)
        else:
            out[k] = [[cls], val]
    return [(base + "/".join(c for c in classes if c), val) for (base, _), (classes, val) in out.items()]


def est_miss_findings(rows: list[dict]) -> list[dict]:
    """rows: fund_est_log 里已公布的记录。偏差大的按净值日合成一条。"""
    by: dict = {}
    for r in rows:
        err = r["actual_pct"] - r["est_pct"]
        if abs(err) >= max(EST_MISS_K * (r.get("mae") or 0), EST_MISS_FLOOR):
            by.setdefault(r["nav_date"], []).append((r, err))
    out = []
    for nd, xs in sorted(by.items()):
        xs.sort(key=lambda x: x[0]["code"])
        grp = _merge_classes([(r["name"] or r["code"], (round(r["actual_pct"], 2), round(r["est_pct"], 2)), (r, err)) for r, err in xs])
        lines = [f"{nm}: 净值 {r['actual_pct']:+.2f}%, 估值 {r['est_pct']:+.2f}%"
                 + (f"(前十大加权 {r['top10_pct']:+.2f}%)" if r.get("top10_pct") is not None else "")
                 + f", 差 {err:+.2f}%, 平时日均误差约 {r.get('mae') or 0:.2f}%" for nm, (r, err) in grp]
        worst_nm, (wr, werr) = max(grp, key=lambda g: abs(g[1][1]))
        out.append({"key": f"fund_est_miss::{nd}::{','.join(r['code'] for r, _ in xs)}", "detector": "fund_est_miss",
                    "level": "info", "title": f"{nd[5:]} 基金估值偏差大: {len(grp)} 只",
                    "summary": f"偏差最大 {worst_nm}: 估 {wr['est_pct']:+.2f}%, 实际 {wr['actual_pct']:+.2f}%",
                    "body": "\n".join(lines + [f"偏差大 = 超过平时日均误差的 {EST_MISS_K:g} 倍且不小于 {EST_MISS_FLOOR:g}%"]),
                    "evidence": {"nav_date": nd, "errs": {r["code"]: round(err, 2) for r, err in xs}}})
    return out


def _nav_changes_sync(code: str) -> dict:
    from services.event_calendar import _no_proxy
    _no_proxy()
    import akshare as ak
    df = ak.fund_open_fund_info_em(symbol=code, indicator="单位净值走势")
    if df is None or df.empty:
        return {}
    return {str(r["净值日期"])[:10]: float(r["日增长率"]) for _, r in df.iterrows()
            if r.get("日增长率") is not None and str(r.get("日增长率")) not in ("", "nan")}


async def _nav_changes(code: str, published: str) -> dict:
    """{日期: 日涨幅%}(东财, 已按分红调整)。3 小时缓存; 页面行情显示有更新的净值日就提前重取。"""
    import time
    c = _nav_cache.get(code)
    if c and time.time() - c[0] < 3 * 3600 and (not published or max(c[1], default="") >= published):
        return c[1]
    try:
        h = await asyncio.to_thread(_nav_changes_sync, code)
    except Exception as e:  # noqa: BLE001
        print(f"[watcher] 净值历史 {code} 失败: {e}")
        return c[1] if c else {}
    if h:
        _nav_cache[code] = (time.time(), h)
    return h


def drop_hits(chg: dict) -> dict | None:
    """chg: {日期: 日涨幅%}。最新净值日的跌幅 / 近 5 个净值日累计跌幅落在这只基金近两年的最差 1% / 2% → 命中。"""
    import numpy as np
    ds = sorted(chg)[-(DROP_YEARS_N + 1):]
    if len(ds) < DROP_MIN_N + 1:
        return None
    r = np.array([chg[d] for d in ds]) / 100
    hit = {}
    q1 = float(np.quantile(r[:-1], DROP_Q1))
    if r[-1] < 0 and r[-1] <= q1:
        hit["day"] = {"pct": round(float(r[-1]) * 100, 2), "line": round(q1 * 100, 2)}
    c5 = np.expm1(np.convolve(np.log1p(r), np.ones(5), "valid"))
    q5 = float(np.quantile(c5[:-5], DROP_Q5))                # 历史窗口不含与最新一天重叠的
    if c5[-1] < 0 and c5[-1] <= q5:
        hit["5d"] = {"pct": round(float(c5[-1]) * 100, 2), "line": round(q5 * 100, 2)}
    return {"date": ds[-1], **hit} if hit else None


def drop_findings(hits: list[tuple[str, str, dict]]) -> list[dict]:
    """hits: [(代码, 名称, drop_hits 的返回)]。按净值日合成一条。"""
    by: dict = {}
    for code, name, h in hits:
        by.setdefault(h["date"], []).append((code, name, h))
    out = []
    for nd, xs in sorted(by.items()):
        xs.sort()
        grp = _merge_classes([(name, (h.get("day", {}).get("pct"), h.get("5d", {}).get("pct")), h) for _code, name, h in xs])
        lines, short = [], []
        for nm, h in grp:
            parts = []
            if "day" in h:
                parts.append(f"当日 {h['day']['pct']:+.2f}%(近两年最差 1% 的线 {h['day']['line']:+.2f}%)")
            if "5d" in h:
                parts.append(f"近 5 个净值日 {h['5d']['pct']:+.2f}%(近两年最差 2% 的线 {h['5d']['line']:+.2f}%)")
            lines.append(f"{nm}: " + ", ".join(parts))
            short.append(f"{nm} " + (f"{h['5d']['pct']:+.1f}%(5 日)" if "5d" in h else f"{h['day']['pct']:+.1f}%(当日)"))
        out.append({"key": f"fund_drop::{nd}::{','.join(c for c, _, _ in xs)}", "detector": "fund_drop", "level": "warn",
                    "title": f"{nd[5:]} 基金净值跌幅超出常见范围: {len(grp)} 只",
                    "summary": "; ".join(short),
                    "body": "\n".join(lines + ["常见范围按每只基金自己近两年的净值涨跌算"]),
                    "evidence": {"nav_date": nd, "hits": {c: h for c, _, h in xs}}})
    return out


async def _record_grouped(findings: list[dict], detector: str) -> list[dict]:
    """按净值日合成的发现: 同一净值日后来又多了几只, 新的一条替代旧的。"""
    fresh = await record(findings)
    for f in fresh:
        nd = f["evidence"]["nav_date"]
        db = await get_db()
        try:
            await db.execute("UPDATE watch_finding SET dismissed = 1 WHERE detector = ? AND key LIKE ? AND key <> ? AND dismissed = 0",
                             (detector, f"{detector}::{nd}::%", f["key"]))
            await db.commit()
        finally:
            await db.close()
    return fresh


async def check_funds() -> list[dict]:
    from datetime import timedelta
    funds = await _held_funds()
    if not funds:
        raise Skip("没有在持的基金", expected=True)
    await log_fund_estimates(funds)
    since = (now_cst() - timedelta(days=7)).strftime("%Y-%m-%d")
    db = await get_db()
    try:
        cur = await db.execute("SELECT * FROM fund_est_log WHERE actual_pct IS NOT NULL AND nav_date >= ?", (since,))
        rows = [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()
    fresh = await _record_grouped(est_miss_findings(rows), "fund_est_miss")
    hits, missing = [], []
    for f in funds:
        chg = await _nav_changes(f["code"], str(f["quote"].get("nav_date") or "")[:10])
        if not chg:
            missing.append(f["name"])
        h = drop_hits(chg)
        if h and h["date"] >= since:
            hits.append((f["code"], f["name"], h))
    note(f"基金 {len(funds)} 只, 已公布可比对的估值 {len(rows)} 条(近 7 天)")
    if missing:
        alert(f"{len(missing)} 只基金的净值历史没取到(东财接口): {'、'.join(missing[:3])}")
    return fresh + await _record_grouped(drop_findings(hits), "fund_drop")


async def _day_buys(code: str, day: str) -> list[dict]:
    db = await get_db()
    try:
        cur = await db.execute("SELECT id, stock_code, action_type, shares, price, trade_date FROM position_actions "
                               "WHERE stock_code = ? AND trade_date = ? AND action_type IN ('BUY', 'ADD') ORDER BY id", (code, day))
        return [dict(r) for r in await cur.fetchall()]
    finally:
        await db.close()


async def _supersede_buy(code: str, day: str, keep_key: str):
    """同一只票同一天后来又买了: 早先那条新买入提醒收起, 由合并后的新一条替代。"""
    db = await get_db()
    try:
        await db.execute("UPDATE watch_finding SET dismissed = 1 WHERE detector = 'fresh_buy' AND code = ? "
                         "AND key LIKE ? AND key <> ? AND dismissed = 0", (code, f"fresh_buy::{code}::{day}::%", keep_key))
        await db.commit()
    finally:
        await db.close()


def _days_ago(n: int) -> str:
    from datetime import timedelta
    return (now_cst() - timedelta(days=n)).strftime("%Y-%m-%d")


async def _dig(fresh: list[dict]) -> None:
    from services import watch_dig
    try:
        await watch_dig.consider(fresh)
    except Exception as e:  # noqa: BLE001
        print(f"[watcher] 深挖判定出错: {e}")


# ---------------- 公告 ----------------
import re as _re

NOTICE_KEYS = _re.compile("减持|增持|问询函|关注函|监管函|警示函|监管措施|立案|调查|处罚|业绩预告|业绩快报|预亏|预减|预增|首亏|扭亏|"
                          "质押|冻结|拍卖|停牌|终止|撤回|重大资产|重组|收购|诉讼|仲裁|退市|风险警示|违规|担保|资金占用|会计差错|"
                          "向特定对象发行|定向增发|可转债|回购|异常波动|中标|重大合同|解除限售|限售股份上市|控制人|控股股东|辞职|股权激励")
NOTICE_SKIP = _re.compile("法律意见书|核查意见|保荐|英文|摘要|(回购|担保|增持)[^暨]{0,14}进展|前十大股东|前十名|行权价|注销.{0,8}回购|为.{0,10}子公司提供担保")
NOTICE_WARN = _re.compile("立案|处罚|问询函|监管函|警示函|关注函|退市|风险警示|减持|冻结|质押|资金占用|违规|预亏|首亏|预减|终止")
NOTICE_CALM = _re.compile("不减持|不转让|延期购回")
NOTICE_EVERY_MIN = 30
_notice_last = {"at": 0.0}


def _notice_list_sync(code: str) -> list[dict]:
    import requests
    j = requests.get("https://np-anotice-stock.eastmoney.com/api/security/ann",
                     params={"sr": "-1", "page_size": "15", "page_index": "1", "ann_type": "A", "client_source": "web",
                             "stock_list": code}, timeout=8,
                     headers={"User-Agent": "Mozilla/5.0", "Referer": "https://data.eastmoney.com/"}).json()
    out = []
    for a in (j.get("data") or {}).get("list") or []:
        title = a.get("title") or ""
        out.append({"art_code": a.get("art_code") or "", "title": title.split(":", 1)[-1].strip(),
                    "time": str(a.get("display_time") or a.get("notice_date") or "")[:16],
                    "types": [c.get("column_name") for c in (a.get("columns") or []) if c.get("column_name")]})
    return out


def notice_text_sync(art_code: str, limit: int = 6000) -> str:
    """公告正文(东财正文接口, 纯文本); 取不到返回 ''。"""
    import requests
    if not art_code:
        return ""
    try:
        d = requests.get("https://np-cnotice-stock.eastmoney.com/api/content/ann",
                         params={"art_code": art_code, "client_source": "web", "page_index": "1"}, timeout=10,
                         headers={"User-Agent": "Mozilla/5.0"}).json().get("data") or {}
    except Exception:  # noqa: BLE001
        return ""
    t = _re.sub(r"[ \t\u3000]+", " ", d.get("notice_content") or "")
    t = _re.sub(r"\n\s*\n+", "\n", t).strip()
    return t[:limit] + ("\n…(后略)" if len(t) > limit else "")


def notice_findings(code: str, name: str, items: list[dict], since: str) -> list[dict]:
    """items: _notice_list_sync 的返回; since: 'YYYY-MM-DD HH:MM', 更早发布的不看。"""
    out = []
    for a in items:
        t = a["title"]
        if a["time"] < since or not a["art_code"] or not NOTICE_KEYS.search(t) or NOTICE_SKIP.search(t):
            continue
        out.append({"key": f"notice::{code}::{a['art_code']}", "detector": "notice", "code": code, "name": name,
                    "level": "warn" if NOTICE_WARN.search(t) and not NOTICE_CALM.search(t) else "info", "title": f"{name} 公告",
                    "summary": t,
                    "body": f"{a['time']} 发布 · {'/'.join(a['types']) or '公告'}\n原文 https://pdf.dfcfw.com/pdf/H2_{a['art_code']}_1.pdf",
                    "evidence": {"art_code": a["art_code"], "notice_title": t, "published": a["time"]}})
    return out


async def check_notices() -> list[dict]:
    import time as _t
    from database import get_config, set_config
    if _t.time() - _notice_last["at"] < NOTICE_EVERY_MIN * 60 - 30:
        note(f"每 {NOTICE_EVERY_MIN} 分钟扫一次, 上次 {datetime.fromtimestamp(_notice_last['at'], _CST):%H:%M}")
        return []
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    if not held and not watched:
        raise Skip("没有 A 股持仓, 观察池也没有 A 股", expected=True)
    since = await get_config("watch_notice_since")
    if not since:                                   # 第一次运行: 只看之后发布的, 不把积压的旧公告全报一遍
        from datetime import timedelta
        since = (now_cst() - timedelta(hours=12)).strftime("%Y-%m-%d %H:%M")
        await set_config("watch_notice_since", since)
    _notice_last["at"] = _t.time()
    out, failed = [], []
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            try:
                items = await asyncio.to_thread(_notice_list_sync, code)
            except Exception:  # noqa: BLE001
                failed.append(name)
                continue
            out += wrap(notice_findings(code, name, items, since))
            await asyncio.sleep(0.3)               # 东财接口别打太密
    total = len(held) + len(watched)
    if failed and len(failed) == total:
        raise Skip("公告接口都取不到(东财)")
    note(f"扫了 {total - len(failed)}/{total} 只, 关键词命中 {len(out)} 条(含已记过的)")
    if failed:
        alert(f"{len(failed)} 只公告没取到: {'、'.join(failed[:3])}")
    return await record(out) if out else []


# ---------------- 盘中: 冲高后跌破分时均价线 ----------------
VWAP_DEFAULT = {"after": "10:00", "margin": 0.003, "hold_min": 10, "min_peak": 0.03}


def vwap_break_finding(code: str, name: str, pts: list[dict], ev: dict, date: str, prev_close: float | None,
                       lim_pct: float) -> dict | None:
    """pts: 当日分时 [{time, price, 手}]。均价线 = 累计(价 × 量) / 累计量(分钟价近似成交均价)。
    冲高 = 跌破前价格相对均价线的最高偏离; 跌破 = after 之后连续 hold_min 个点低于均价 margin, 且此前站上过均价线。"""
    cfg = {**VWAP_DEFAULT, **(ev or {})}
    px, vwap, cv, ca = [], [], 0.0, 0.0
    for p in pts:
        price = p.get("price")
        if not price:
            continue
        v = float(p.get("手") or 0)
        cv, ca = cv + v, ca + price * v
        px.append((p.get("time") or "", price))
        vwap.append(ca / cv if cv else price)
    k = int(cfg["hold_min"])
    for i in range(len(px)):
        if px[i][0] < cfg["after"] or i + 1 < k:
            continue
        run = range(i - k + 1, i + 1)
        if not all(px[j][1] < vwap[j] * (1 - cfg["margin"]) for j in run):
            continue
        before = range(0, i - k + 1)
        if not any(px[j][1] >= vwap[j] for j in before):
            continue
        peak_j = max(before, key=lambda j: px[j][1] / vwap[j])
        peak = px[peak_j][1] / vwap[peak_j] - 1
        if peak < cfg["min_peak"]:
            return None                     # 只看当天第一次跌破; 冲得不够高的不算
        t, price = px[i]
        if prev_close and price <= prev_close * (1 - lim_pct / 100) + 0.01:
            return None                     # 跌停附近, 不是均价线的事
        start = px[i - k + 1]
        return {"key": f"vwap_break::{code}::{date}", "detector": "vwap_break", "code": code, "name": name, "level": "warn",
                "title": f"{name} 冲高后跌破分时均价线",
                "summary": f"{px[peak_j][0]} 高出均价 {peak * 100:.1f}%, {start[0]} 起跌破, 到 {t} 仍在线下(现价 {price:g}, 均价 {vwap[i]:.2f})",
                "body": "\n".join([f"触发你的盯盘纪律: 冲高 ≥{cfg['min_peak'] * 100:g}% 后跌破分时均价线, "
                                    f"低于均价 {cfg['margin'] * 100:g}% 持续 {k} 分钟({cfg['after']} 以后)"]
                                   + list((ev or {}).get("lines") or [])),
                "evidence": {"time": t, "price": price, "vwap": round(vwap[i], 3), "peak": round(peak, 4),
                             "peak_time": px[peak_j][0], "break_start": start[0]}}
    return None


async def check_vwap_breaks() -> list[dict]:
    import services.tdx_client as tdx
    from services import analyzers
    from services.market_review import _limit_pct
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到分时", expected=True)
    held = await _held_a_shares()
    if not held:
        raise Skip("没有 A 股持仓", expected=True)
    date = today()
    ev = (analyzers.watch_events_all() or {}).get("vwap_break") or {}
    db = await get_db()
    try:
        cur = await db.execute("SELECT code FROM watch_finding WHERE detector = 'vwap_break' AND date = ?", (date,))
        done = {r[0] for r in await cur.fetchall()}
    finally:
        await db.close()
    out, got = [], 0
    for code, name in held.items():
        if code in done:
            continue
        m = await tdx.minute(code)
        if not m or str(m.get("date") or "").replace("-", "") != date.replace("-", ""):
            continue
        got += 1
        q = await tdx.quote(code) or {}
        f = vwap_break_finding(code, name, m.get("points") or [], ev, date, q.get("prev_close"), _limit_pct(code, name))
        if f:
            out.append(f)
    note(f"持仓 {len(held)} 只, 今天已提醒 {len(done)} 只, 本次看了 {got} 只")
    return await record(out, date) if out else []


# ---------------- 重点监控 ----------------
KM_ENDING_DAYS = 1


def key_monitor_findings(code: str, name: str, item: dict, date: str) -> list[dict]:
    """key_monitor.find 的一项(监控中) → 进入监控一条 + 临近到期一条(剩 ≤ KM_ENDING_DAYS 个交易日)。"""
    if not item or item.get("state") != "current":
        return []
    span = f"{item['start']} ~ {item['end']}"
    chg = f", 监控期以来 {item['change'] * 100:+.1f}%(较开始前收盘 {item['base_close']})" if item.get("change") is not None else ""
    ev = {k: item.get(k) for k in ("start", "end", "days_left", "base_close", "change")}
    left = item.get("days_left")
    out = [{"key": f"key_monitor::{code}::{item['start']}", "detector": "key_monitor", "code": code, "name": name,
            "level": "warn", "title": f"{name} 在交易所重点监控期内(至 {item['end'][5:]})",
            "summary": f"重点监控 {span}" + (f", 还剩 {left} 个交易日" if left is not None else "") + chg,
            "body": f"交易所重点监控 {span}{chg}。监控期内交易所关注该股的异常交易, 止日收盘后解除; 以交易所公告为准。",
            "evidence": ev}]
    if left is not None and left <= KM_ENDING_DAYS:
        when = "今天" if left == 0 else "下一个交易日"
        out.append({"key": f"key_monitor::{code}::{item['end']}::ending", "detector": "key_monitor", "code": code, "name": name,
                    "level": "info", "title": f"{name} 重点监控{when}到期",
                    "summary": f"重点监控 {span}, {when}({item['end']})收盘后解除" + chg,
                    "body": f"重点监控 {span}, {when}收盘后解除{chg}。", "evidence": ev})
    return out


async def check_key_monitors() -> list[dict]:
    from services import key_monitor as km
    from services.providers import gateway
    if "key_monitors" not in await gateway.capabilities():
        raise Skip("没接提供重点监控名单的扩展数据源", expected=True)
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    if not held and not watched:
        raise Skip("没有 A 股持仓, 观察池也没有 A 股", expected=True)
    data = await km.fetch(force=True)
    if data is None:
        raise Skip("重点监控名单没取到")
    date, out = today(), []
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            item = km.find(data, code)
            if item and item["state"] == "current":
                out += wrap(key_monitor_findings(code, name, await km.lookup(code), date))
    note(f"名单 {len(data.get('current') or [])} 只监控中, 持仓与观察池命中 {len({f['code'] for f in out})} 只")
    return await record(out, date) if out else []


# ---------------- 宽基 ETF 盘中爆量 ----------------
def etf_burst_finding(ep: dict, date: str) -> dict:
    """etf_burst.scan 的一段(可能几个指数同时放量) → 发现(市场层面, 不挂个股)。"""
    from services import etf_burst as eb
    span = ep["start"] if ep["start"] == ep["end"] else f"{ep['start']}~{ep['end']}"
    parts = sorted(ep["parts"], key=lambda p: -p["ratio"] / p["line"])

    def one(p: dict) -> str:
        d = "" if p["chg"] is None else f", 这段指数 ETF {eb.direction(p['chg'])}({p['chg'] * 100:+.2f}%)"
        return f"{p['index']} {p['ratio']:.1f} 倍({p['amount'] / 1e8:.1f} 亿{d})"
    who = "、".join(p["index"] for p in parts)
    lead = max(parts[0]["by"].items(), key=lambda x: x[1])[0]
    return {"key": f"etf_burst::{date}::{ep['start']}", "detector": "etf_burst", "code": "", "name": "宽基 ETF",
            "level": "info", "title": f"{who} ETF 盘中爆量 {span}",
            "summary": f"{span} 5 分钟成交额是平时同一时段的: " + "; ".join(one(p) for p in parts),
            "body": f"成交最大的是{eb.ETFS.get(lead, lead)}。平时 = 前 {eb.BASE_DAYS} 个交易日同一时段的均值。"
                    "每个指数单独看、门槛各自标定, 2026 年每个指数平均每月约 2~3 天达到; 放量之后往哪边走没有稳定规律。",
            "evidence": {"start": ep["start"], "end": ep["end"],
                         "parts": [{k: p[k] for k in ("index", "time", "ratio", "line", "amount", "base", "chg", "by")} for p in parts]}}


async def check_etf_burst() -> list[dict]:
    import services.tdx_client as tdx
    from services import etf_burst as eb
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到 5 分钟线", expected=True)
    date = today()
    r = await eb.today_bursts(date)
    if not r:
        raise Skip("拿不到宽基 ETF 的 5 分钟线")
    if not r["has_today"]:
        raise Skip("5 分钟线里还没有今天的数据")
    eps = r["episodes"]
    top = max(r["groups"], key=lambda g: g["ratio"] / g["line"], default=None)
    note(f"{len(r['groups'])} 个指数, 今天爆量 {len(eps)} 段" + (f"(离门槛最近: {top['index']} {top['ratio']:.1f}/{top['line']:g} 倍)" if top else ""))
    return await record([etf_burst_finding(e, date) for e in eps], date) if eps else []


# ---------------- 规则监控(看板见 services/rule_watch.py) ----------------
def _rule_lines(id_: str) -> list[str]:
    from services import analyzers
    return list((((analyzers.watch_events_all() or {}).get("rule_watch") or {}).get(id_) or {}).get("lines") or [])


async def _rule_targets() -> tuple[dict, dict]:
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    if not held and not watched:
        raise Skip("没有 A 股持仓, 观察池也没有 A 股", expected=True)
    return held, watched


def spike_finding(code: str, name: str, s: dict, date: str) -> dict:
    from services.rule_watch import hm
    back = f"随后 5 分钟回吐了涨幅的 {s['back'] * 100:.0f}%" if s["back"] > 0.05 else "随后 5 分钟没有回吐"
    return {"key": f"spike::{code}::{date}", "detector": "spike", "code": code, "name": name, "level": "warn",
            "title": f"{name} 单独急拉, 同行业没跟",
            "summary": f"{hm(s['start'])}~{hm(s['end'])} 涨 {s['up'] * 100:.1f}%, 同行业 {s['n_peer']} 只同期平均 {s['peer'] * 100:+.1f}%; {back}",
            "body": "\n".join(["5 分钟内涨 ≥4.5%、没有封板、同行业其他票同期平均不到 0.5% 时记录, 每只每天记第一次。"] + _rule_lines("spike")),
            "evidence": {k: s[k] for k in ("start", "end", "up", "back", "peer", "n_peer", "price")}}


async def check_spikes() -> list[dict]:
    import services.tdx_client as tdx
    from services import rule_watch as rw
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到分时", expected=True)
    held, watched = await _rule_targets()
    date, got = today(), 0
    out = []
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            m = await tdx.minute(code)
            if not m or str(m.get("date") or "").replace("-", "") != date.replace("-", ""):
                continue
            got += 1
            iso = await rw.isolated_spikes(code, name, m, (await tdx.quote(code) or {}).get("prev_close"))
            if iso:
                out += wrap([spike_finding(code, name, iso[0], date)])
    note(f"看了 {got}/{len(held) + len(watched)} 只")
    return await record(out, date) if out else []


HOT_LIGHTS = ("heat", "bias", "runup", "redline")


def hot_finding(code: str, name: str, now: list[dict], before: list[dict], date: str) -> dict | None:
    """now / before: 今天与上一交易日的灯。今天有新达到的才出一条, 把已达到的几项合在一起。"""
    was = {x["id"] for x in before if x["level"] == "on"}
    on = [x for x in now if x["id"] in HOT_LIGHTS and x["level"] == "on"]
    fresh = [x for x in on if x["id"] not in was]
    if not fresh:
        return None
    return {"key": f"rule_hot::{code}::{date}", "detector": "rule_hot", "code": code, "name": name, "level": "info",
            "title": f"{name} 短期涨幅过大: {'、'.join(x['label'] for x in fresh)}",
            "summary": "; ".join(f"{x['label']} {x['text']}" for x in on),
            "body": "\n".join(["今天收盘新达到的规则, 完整的灯见「盘面 → 规则监控」。"] + [t for x in fresh for t in _rule_lines(x["id"])]),
            "evidence": {"on": [x["id"] for x in on], "fresh": [x["id"] for x in fresh]}}


async def check_rule_hot() -> list[dict]:
    from services import abnormal_move
    from services import rule_watch as rw
    held, watched = await _rule_targets()
    date, out, got = today(), [], 0
    for group, wrap in ((held, list), (watched, as_watchlist)):
        for code, name in group.items():
            bars = await rw.daily_bars(code)
            if not bars or bars[-1]["date"] != date:
                continue
            got += 1
            ab = rw.redline_light(await abnormal_move.get(code, date))
            before = rw.daily_lights(bars[:-1])
            f = hot_finding(code, name, rw.daily_lights(bars) + ([ab] if ab and ab["level"] == "on" else []), before, date)
            if f:
                out += wrap([f])
    if not got:
        raise Skip("今天的日线还没出来")
    note(f"看了 {got}/{len(held) + len(watched)} 只")
    return await record(out, date) if out else []


def loss_finding(code: str, name: str, x: dict, cost: float, date: str) -> dict:
    return {"key": f"loss_weak::{code}::{date}", "detector": "loss_weak", "code": code, "name": name, "level": "warn",
            "title": f"{name} 浮亏且走弱",
            "summary": f"比持仓成本 {cost:.2f} {x['text']}, {'、'.join(x['why'])}",
            "body": "\n".join(["现价比持仓成本低 5% 以上, 同时收在 10 日线下或近 5 日波动明显放大。从正常转成这个状态的当天记一次。"] + _rule_lines("loss")),
            "evidence": {"cost": cost, "pl": x["text"], "why": x["why"]}}


async def check_loss_weak() -> list[dict]:
    from services import rule_watch as rw
    held, costs = await _held_a_shares(), await rw.held_costs()
    if not held:
        raise Skip("没有 A 股持仓", expected=True)
    date, out, got = today(), [], 0
    for code, name in held.items():
        bars = await rw.daily_bars(code)
        if not bars or bars[-1]["date"] != date:
            continue
        got += 1
        now, before = rw.loss_light(bars, costs.get(code)), rw.loss_light(bars[:-1], costs.get(code))
        if now and now["level"] == "on" and (before or {}).get("level") != "on":
            out.append(loss_finding(code, name, now, costs[code], date))
    if not got:
        raise Skip("今天的日线还没出来")
    note(f"看了 {got}/{len(held)} 只持仓")
    return await record(out, date) if out else []


def style_finding(s: dict, date: str) -> dict:
    other = s["b"] if s["lead"] == s["a"] else s["a"]
    return {"key": f"style::{s['id']}::{date}", "detector": "style", "code": "", "name": s["label"], "level": "info",
            "title": f"{s['label']}换边: {s['lead']}开始强于{other}",
            "summary": f"最近 10 个交易日{s['lead']}比{other}多涨 {abs(s['diff']) * 100:.1f} 个百分点",
            "body": "\n".join(["10 日涨幅差换了方向, 且差距超过 1 个百分点。"] + _rule_lines("style")), "evidence": {k: s[k] for k in ("id", "lead", "diff", "since")}}


async def check_style() -> list[dict]:
    import services.tdx_client as tdx
    from services import rule_watch as rw
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到指数日线", expected=True)
    date = today()
    st = await rw.styles()
    if not st or any(s["as_of"] != date for s in st):
        raise Skip("今天的指数日线还没出来")
    note("; ".join(f"{s['label']}: {s['lead']}占优第 {s['days']} 天({abs(s['diff']) * 100:.1f} 个百分点)" for s in st))
    out = [style_finding(s, date) for s in st if s["flipped"]]
    return await record(out, date) if out else []


async def check_rule_scan() -> list[dict]:
    """全市场收盘扫描, 每天一次, 只存档给看板用, 不出提醒。"""
    import services.tdx_client as tdx
    from services import etf_burst as eb
    from services import rule_watch as rw
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用", expected=True)
    date = today()
    last = await rw.last_scan()
    if not last or last["date"] != date:
        r = await rw.market_scan(date)
        if r["got"] < r["universe"] * 0.5:
            raise Skip(f"今天的日线没出全({r['got']}/{r['universe']} 只)")
        last = {**r, "tail": await eb.closing(date)}
        await rw.save_scan(last)
    note(f"扫了 {last['got']} 只: 离严重异动线不到 15% 的 {len(last['redline'])} 只, 卡在线下的 {len(last['stuck'])} 只")
    return []


def after_hours_finding(r: dict, date: str) -> dict:
    return {"key": f"after_hours::{r['code']}::{date}", "detector": "after_hours", "code": r["code"], "name": r["name"], "level": "info",
            "title": f"{r['name']} 盘后大单 {r['amount'] / 1e4:.0f} 万",
            "summary": f"15:05~15:30 按收盘价成交 {r['amount'] / 1e4:.0f} 万, 占全天 {r['ratio'] * 100:.1f}%",
            "body": "\n".join(["盘后固定价格成交不影响价格, 也分不出是买方还是卖方主动。"] + _rule_lines("after_hours")),
            "evidence": {k: r.get(k) for k in ("amount", "ratio", "pct", "price")}}


_ah_day: dict = {"date": "", "n": 0, "hits": 0}


async def check_after_hours() -> list[dict]:
    import services.tdx_client as tdx
    from services import after_hours as ah
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 拿不到全市场代码", expected=True)
    date = today()
    if _ah_day["date"] == date:
        note(f"今天已扫过 {_ah_day['n']} 只, 达到提醒线 {_ah_day['hits']} 只")
        return []
    r = await ah.scan(date)
    if r["got"] < r["total"] * 0.7:
        raise Skip(f"行情没取全({r['got']}/{r['total']} 只)")
    _ah_day.update(date=date, n=r["got"], hits=len(r["hits"]))
    note(f"扫了 {r['got']} 只, 达到提醒线 {len(r['hits'])} 只")
    held = await _held_a_shares()
    watched = await _watched_a_shares(held)
    out = []
    for group, wrap in ((held, list), (watched, as_watchlist)):
        out += wrap([after_hours_finding(x, date) for c in group if (x := r["rows"].get(c)) and x["ratio"] >= ah.RATIO])
    return await record(out, date) if out else []


_EBB_TEXT = {
    "dt": ("跌停家数 15 分钟内扩大", lambda e: f"{e['from']}~{e['to']} 跌停由 {e['prev']} 家增至 {e['cur']} 家(+{e['delta']})"),
    "dt_drop": ("跌停家数 15 分钟内减少", lambda e: f"{e['from']}~{e['to']} 跌停由 {e['prev']} 家减至 {e['cur']} 家(-{e['delta']})"),
    "zbl": ("炸板率 15 分钟内骤升", lambda e: f"{e['from']}~{e['to']} 炸板率由 {e['prev']:.0f}% 升至 {e['cur']:.0f}%(+{e['delta']:.0f} 个百分点, 现涨停 {e['zt']} 家、炸板 {e['zb']} 家)"),
    "zbl_drop": ("炸板率 15 分钟内骤降", lambda e: f"{e['from']}~{e['to']} 炸板率由 {e['prev']:.0f}% 降至 {e['cur']:.0f}%(-{e['delta']:.0f} 个百分点, 现涨停 {e['zt']} 家、炸板 {e['zb']} 家)"),
    "crash": ("昨日连板股盘中大跌", lambda e: f"{e['from']}~{e['to']} 昨日 2 连板以上的股票新增 {e['delta']} 家盘中跌超 7%(今天累计 {e['cur']} 家)"),
    "reseal": ("昨日连板股炸板后回封", lambda e: f"{e['from']}~{e['to']} 昨日 2 连板以上的股票新增 {e['delta']} 家炸板后回封(今天累计 {e['cur']} 家)"),
    "repair": ("昨日连板股深水翻红", lambda e: f"{e['from']}~{e['to']} 昨日 2 连板以上、今天跌过 7% 的股票新增 {e['delta']} 家翻红(今天累计 {e['cur']} 家)"),
    "dt_level": ("跌停家数达到 50 家", lambda e: f"{e['to']} 跌停 {e['cur']} 家, 今天首次达到 50 家"),
    "zbl_level": ("炸板率达到 55%", lambda e: f"{e['to']} 炸板率 {e['cur']:.0f}%(涨停 {e['zt']} 家、炸板 {e['zb']} 家), 今天首次达到 55%"),
    "prem_level": ("昨日涨停股平均跌幅达到 1.5%", lambda e: f"{e['to']} 昨日涨停股平均涨幅 {e['cur']:+.2f}%, 今天首次低于 -1.5%"),
    "ditian": ("地天板", lambda e: f"{e['name']}({e['code']}) 今天先封跌停、{e['to']} 前后封上涨停"),
    "rotation": ("主线频繁切换", lambda e: f"{e['from']}~{e['to']} 涨停最多的行业换了 {e['delta']} 次: {' → '.join(e['path'])}"),
}
_EBB_RATE = {"dt": "1.2", "dt_drop": "1.1", "zbl": "1.3", "zbl_drop": "1.8", "crash": "1.4", "reseal": "1.8",
             "repair": "1.1", "dt_level": "1.3", "zbl_level": "1.3", "prem_level": "1.2", "ditian": "1.8", "rotation": "2.2"}
_EBB_DAILY = ("dt_level", "zbl_level", "prem_level")     # 每天至多一条


def market_ebb_finding(e: dict, date: str) -> dict:
    """market_ebb 的一个事件 → 发现(市场层面; 地天板挂到那只股票上)。"""
    kind = e["kind"]
    title, fmt = _EBB_TEXT[kind]
    summary = fmt(e)
    h, m = map(int, e["to"].split(":"))
    bucket = f"{h:02d}:{0 if m < 30 else 30:02d}"
    key = (f"market_ebb::{date}::{kind}" if kind in _EBB_DAILY
           else f"market_ebb::{date}::ditian::{e['code']}" if kind == "ditian"
           else f"market_ebb::{date}::{kind}::{bucket}")
    names = e.get("names") or []
    body = (f"{summary}。" + (f"新增的有: {'、'.join(names[:8])}。" if names else "")
            + "口径为涨停 / 炸板 / 跌停 / 昨日涨停池(同花顺为主、东财兜底), 不含 ST、北交所与新股"
            + ("; 主线指涨停家数最多的东财行业" if kind == "rotation" else "")
            + f"。按 2024 年下半年起全市场 5 分钟线还原, 这一档平均每月约 {_EBB_RATE[kind]} 天出现。只陈述盘面变化, 不推断后市。")
    return {"key": key, "detector": "market_ebb", "code": e.get("code") or "",
            "name": e.get("name") if kind == "ditian" else "全市场",
            "level": "info", "title": title, "summary": summary, "body": body,
            "evidence": {k: v for k, v in e.items() if k != "names"} | ({"names": names[:12]} if names else {})}


async def check_market_ebb() -> list[dict]:
    from services import market_ebb as me
    n = now_cst()
    t = n.hour * 60 + n.minute
    if t % 5:
        return []
    date = today()
    frame = await me.snapshot(date, t)
    if frame is None:
        raise Skip("拿不到涨停池系数据")
    evs = me.window_events(date, frame)
    rate = me.zbl(frame)
    note(f"跌停 {frame['dt']} 家, 涨停 {frame['zt']} 炸板 {frame['zb']}"
         + (f"(炸板率 {rate:.0f}%)" if rate is not None else "")
         + f", 昨日连板股 大跌 {frame['crash_n']} / 回封 {frame['reseal_n']} / 翻红 {frame['repair_n']} 家"
         + (f", 昨日涨停溢价 {frame['prem']:+.2f}%" if frame.get("prem") is not None else "")
         + (f", 主线 {frame['leader']}({frame['leader_n']} 家涨停)" if frame.get("leader") else "")
         + (f"; 触发 {len(evs)} 项" if evs else ""))
    return await record([market_ebb_finding(e, date) for e in evs], date) if evs else []


async def check_outcomes() -> list[dict]:
    """收盘后给最近的提醒补事后走势(services.watch_outcome), 不产生新提醒。"""
    import services.tdx_client as tdx
    from services import watch_outcome
    if not tdx.is_enabled():
        raise Skip("TDX 数据源没启用, 取不到 1 分钟线与日线", expected=True)
    r = await watch_outcome.fill()
    note(f"新记 {r['added']} 条, 更新 {r['updated']} 条, 还有 {r['pending']} 条等后面的交易日补齐")
    return []


def note_check_finding(note: dict, i: int, c: dict, actual: str, date: str) -> dict:
    """档案结论的一个条件命中 → 发现。falsify 记 warn, verify 记 info。"""
    from services import note_checks as nc
    kind_cn = nc.KIND_CN[c["kind"]]
    verb = "触发" if c["kind"] == "falsify" else "满足"
    name = note.get("name") or note["code"]
    summary = f"{note['said_on']} 的结论{kind_cn}已{verb}: {c['desc']}({actual})"
    return {"key": f"note_check::{note['id']}::{i}", "detector": "note_check", "code": note["code"], "name": name,
            "level": "warn" if c["kind"] == "falsify" else "info",
            "title": f"{name} 档案结论{kind_cn}{verb}", "summary": summary,
            "body": f"{summary}。原结论: {note['text']}" + (f" 推翻条件原文: {note['falsify_if']}" if note.get("falsify_if") else "")
                    + " 这条结论在档案里已标出, 问答引用前会先核对; 是否作废由你在问答或档案页决定。",
            "evidence": {"note_id": note["id"], "check": c, "actual": actual}}


async def check_note_checks() -> list[dict]:
    from services import note_checks as nc
    from services import stock_notes as sn
    from services.market_data import _kline_tencent_a, get_realtime_quotes, normalize_stock_code, split_stock_code
    todo = []
    for r in await sn.entries():
        if r.get("kind") != "结论":
            continue
        done = {h.get("i") for h in sn.hits_of(r)}
        todo += [(r, i, c) for i, c in enumerate(nc.parse(r.get("checks"))) if i not in done]
    if not todo:
        raise Skip("档案里没有待核对的结构化条件", expected=True)
    codes = sorted({r["code"] for r, _, _ in todo})
    quotes = await get_realtime_quotes(codes)
    n = now_cst()
    after_close = n.hour * 60 + n.minute >= 905
    closes: dict[str, list[float]] = {}
    for r, _, c in todo:
        if c["field"] == "ma" and r["code"] not in closes and split_stock_code(normalize_stock_code(r["code"]))[0] == "A":
            try:
                df = await asyncio.to_thread(_kline_tencent_a, r["code"], 260)
                closes[r["code"]] = [float(x) for x in df["收盘"]] if len(df) else []
            except Exception:  # noqa: BLE001
                closes[r["code"]] = []
    date = today()
    out = []
    for r, i, c in todo:
        q = quotes.get(normalize_stock_code(r["code"])) or quotes.get(r["code"]) or {}
        actual = nc.evaluate(c, q, closes.get(r["code"]), after_close)
        if actual:
            await sn.add_hit(r["id"], {"i": i, "kind": c["kind"], "desc": c["desc"], "actual": actual, "date": date})
            out.append(note_check_finding(r, i, c, actual, date))
    note(f"{len(todo)} 个条件({len(codes)} 只票), 命中 {len(out)} 个")
    return await record(out, date) if out else []


async def intraday_loop():
    """盘中检测要及时, 不跟 watcher_loop 的 10 分钟节奏, 交易日每分钟一次: 冲高后跌破均价线 10:00~15:00,
    宽基 ETF 盘中爆量 9:40~14:57, 孤立急拉 9:45~15:00, 情绪退潮帧差 9:35~14:55(每 5 分钟拍一帧)。新记下的照样交给深挖判定。"""
    from services.market_data import _is_a_share_trading_day
    from services import watch_health
    while True:
        try:
            n = now_cst()
            t = n.hour * 60 + n.minute
            for det, _label, lo, hi, any_day, fn in SCHEDULE:
                if det in FAST and lo <= t <= hi and (any_day or _is_a_share_trading_day(n.date())):
                    fresh = await watch_health.run_tracked(det, fn)
                    if isinstance(fresh, list) and fresh:
                        asyncio.create_task(_dig(fresh))
        except Exception as e:  # noqa: BLE001
            print(f"[watcher] 盘中循环出错: {e}")
        await asyncio.sleep(60)


# (检测器 id, 名称, 起, 止(分钟, 北京时间), 非交易日也跑, 函数); watcher_loop 与 watch_health.status 共用
SCHEDULE = (
    ("fresh_buy", "新买入", 540, 1200, False, check_fresh_buys),
    ("unlock_soon", "临近解禁", 540, 1200, False, check_unlocks),
    ("close_events", "尾盘拉升/收盘封板", 905, 1200, False, check_close_events),
    ("books_drift", "账本与券商核对", 920, 1200, False, check_books_drift),
    ("jgd_review", "交割单核对", 960, 1200, False, check_jgd_review),
    ("redline", "尾盘严重异动红线", 870, 897, False, check_redline),
    ("key_monitor", "重点监控名单", 540, 1200, False, check_key_monitors),
    ("note_check", "档案结论条件核对", 575, 1200, False, check_note_checks),
    ("risk_hits", "排雷命中", 1005, 1200, False, check_risk_hits),
    ("funds", "基金估值偏差/净值跌幅", 540, 1380, True, check_funds),
    ("notice", "公告", 480, 1380, True, check_notices),
    ("vwap_break", "冲高后跌破均价线", 600, 900, False, check_vwap_breaks),
    ("etf_burst", "宽基 ETF 盘中爆量", 580, 897, False, check_etf_burst),
    ("market_ebb", "盘面情绪帧差", 575, 895, False, check_market_ebb),
    ("spike", "孤立急拉", 585, 900, False, check_spikes),
    ("loss_weak", "浮亏且走弱", 870, 960, False, check_loss_weak),
    ("rule_hot", "短期涨幅过大", 910, 1200, False, check_rule_hot),
    ("style", "大小盘 / 红利成长换边", 910, 1200, False, check_style),
    ("after_hours", "盘后固定价格大单", 931, 1200, False, check_after_hours),
    ("rule_scan", "全市场异动扫描", 945, 1200, False, check_rule_scan),
    ("outcomes", "提醒事后走势记账", 910, 925, False, check_outcomes),
)
FAST = ("vwap_break", "etf_burst", "market_ebb", "spike")              # 由 intraday_loop 每分钟跑, watcher_loop 跳过


async def rerun(det: str) -> dict:
    """页面手动重跑一个检测器(不看时间窗)。核对券商现金会清掉当天的读取次数与缓存, 重新去读一次。
    返回该检测器最新的运行记录; 不认识的 id 返回 {"error"}。"""
    from services import watch_health
    fn = next((f for d, _l, _lo, _hi, _a, f in SCHEDULE if d == det), None)
    if fn is None:
        return {"error": f"没有检测器 {det}"}
    if det == "books_drift":
        _cash_day.clear()
    fresh = await watch_health.run_tracked(det, fn)
    if isinstance(fresh, list) and fresh:
        asyncio.create_task(_dig(fresh))
    st = await watch_health.status()
    return next((d for d in st["detectors"] if d["detector"] == det), {})


async def undismiss(finding_id: int) -> bool:
    db = await get_db()
    try:
        cur = await db.execute("UPDATE watch_finding SET dismissed = 0 WHERE id = ?", (finding_id,))
        await db.commit()
        return cur.rowcount > 0
    finally:
        await db.close()


async def watcher_loop():
    """每 10 分钟。A 股交易日: 9:00~20:00 看新买入与临近解禁; 15:05~20:00 看持仓与观察池的尾盘拉升/收盘封板;
    14:30~14:57 看持仓离严重异动红线多远; 9:00~20:00 看持仓与观察池在不在重点监控名单; 15:20~20:00 核现金; 16:45~20:00 看持仓与观察池的排雷命中(私仓收盘任务写完当日标记后)。
    每天 9:00~23:00 看基金估值偏差与净值跌幅(净值傍晚到夜里陆续公布); 每天 8:00~23:00 每 30 分钟扫一次公告。"""
    from services.market_data import _is_a_share_trading_day
    from services import watch_dig, watch_health
    try:
        n = await watch_dig.interrupt_stale()
        if n:
            print(f"[watcher] 上次没查完的深挖 {n} 条, 已标记为中断")
    except Exception as e:  # noqa: BLE001
        print(f"[watcher] 标记中断深挖失败: {e}")
    while True:
        try:
            n = now_cst()
            t = n.hour * 60 + n.minute
            trading = _is_a_share_trading_day(n.date())
            for det, _label, lo, hi, any_day, fn in SCHEDULE:
                if det not in FAST and lo <= t <= hi and (trading or any_day):
                    fresh = await watch_health.run_tracked(det, fn)
                    if isinstance(fresh, list) and fresh:
                        asyncio.create_task(_dig(fresh))
            await asyncio.sleep(600)
        except Exception as e:
            print(f"[watcher] Loop error: {e}")
            await asyncio.sleep(600)
