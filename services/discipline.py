"""交易纪律: 使用者自己定的纪律清单, 逐条对照实际成交。

纪律清单是本机的一个 JSON(默认 ~/data/rule-library-mine/discipline.json, 环境变量 LICAI_DISCIPLINE 可改), 不进仓库:

    {"rules": [{"id": "d01", "title": "...", "text": "...", "enabled": true,
                "check": {"type": "chase_up", "params": {"pct": 5}} | null,
                "hint": "出处给的参考数值", "refs": [{"src": "library" | "handbook" | "mine", "id": "...", "title": "..."}]}]}

check 为空的规则没法从成交里机械核对, 留给复盘时的模型对照。没有这个文件时, 用 CHECKS 生成一份全部未启用的通用清单。

check 对照的口径(全部是已发生成交的事实, 不评价对错):
  买入类按「决策」计: 同一标的同一天同方向的多笔成交合并为一次。持仓成本按成交流水以移动平均重放(卖出不改成本,
  份额拆分折算), 金额一律折人民币。买入之后的走势取买点回看(services.entry_review)的第 5 / 20 个交易日结果(超额相对中证1000),
  只有 A 股个股与场内 ETF 有。
"""
from __future__ import annotations

import asyncio
import json
import os
import statistics
from datetime import date, timedelta
from pathlib import Path

ER_WAIT = 8           # 秒: 等买点回看的上限; 首次计算要拉 K 线, 超时就先不出依赖它的几条(启动时已预热)

# type → 说明。params: [(key, 标签, 单位)]; unit: 计数对象
CHECKS = {
    "chase_up": {"label": "盘中已大涨时买入", "unit": "次买入", "params": [("pct", "买入价较前收涨幅 ≥", "%")],
                 "desc": "买入价相对前一日收盘的涨幅达到阈值算违反。A 股个股与场内 ETF。"},
    "buy_day_high": {"label": "买在当日高位", "unit": "次买入", "params": [("pos", "买入价在当日高低区间的位置 ≥", "%")],
                     "desc": "0% = 当日最低, 100% = 当日最高。A 股个股与场内 ETF。"},
    "avg_down": {"label": "浮亏时加仓摊平", "unit": "次加仓", "params": [("pct", "买入价低于持仓成本 ≥", "%")],
                 "desc": "已持有时以低于移动平均成本的价格买入。"},
    "after_run": {"label": "买入已大涨的票", "unit": "次买入", "params": [("pct", "买入前 20 个交易日已涨 ≥", "%")],
                  "desc": "A 股个股与场内 ETF。"},
    "high_board": {"label": "追高位连板", "unit": "次买入", "params": [("boards", "买入前一交易日已连板 ≥", "板")],
                   "desc": "按本地涨停档案的连板数, 只看 A 股个股; 档案开始之前的买入不计。"},
    "risk_high": {"label": "买入暴跌风险高档的票", "unit": "次买入", "params": [("decile", "买入前一日暴跌风险 ≥ 第", "档")],
                  "desc": "风险分来自分析插件的价量模型, 按当天全市场排名分 10 档, 第 10 档是最高的 10%。档位是排名不是概率: "
                          "明细里附上该档历史样本外 60 日内暴跌(跑输全市场 30 个点以上)的比例。没装插件时不可用。"},
    "position_cap": {"label": "单票仓位超上限", "unit": "次买入", "params": [("pct", "买入后该票持仓成本占总资产 >", "%")],
                     "desc": "总资产取买入前最近一次每日资产快照, 快照开始之前的买入不计。"},
    "big_loss_exit": {"label": "亏损超过止损幅度才卖", "unit": "次亏损卖出", "params": [("pct", "卖出价低于持仓成本 ≥", "%")],
                      "desc": "只看亏损卖出; 亏损幅度按移动平均成本算。"},
    "pause_after_losses": {"label": "连续亏损后没停手", "unit": "轮连亏",
                           "params": [("n", "连续亏损卖出 ≥", "次"), ("days", "之后不买入的天数", "天")],
                           "desc": "连续 n 次亏损卖出之后的若干自然日内又有买入算违反。"},
    "size_after_losses": {"label": "连续亏损后放大买入金额", "unit": "轮连亏后的买入",
                          "params": [("n", "连续亏损卖出 ≥", "次"), ("k", "下一次买入金额 ≥ 此前 10 次中位数的", "倍")],
                          "desc": "只看每轮连亏之后的第一次买入。"},
    "rebuy_cleared": {"label": "清仓后很快买回", "unit": "次买回", "params": [("days", "清仓后几天内买回", "天")],
                      "desc": "持股归零之后的下一次买入, 与清仓日相隔的自然日不超过阈值算违反。"},
    "same_day_round": {"label": "同一标的同日既买又卖", "unit": "次买入", "params": [],
                       "desc": "同一标的同一天两个方向都有成交。"},
    "overtrade": {"label": "单日买入次数过多", "unit": "个交易日", "params": [("n", "单日买入决策 >", "次")],
                  "desc": "按决策计, 同一标的同一天多笔算一次。"},
    "unplanned": {"label": "计划外开新仓", "unit": "次新开仓",
                  "params": [],
                  "desc": "新开仓的票不在前一复盘日放进三条道的票里, 也不在当日的交易计划里。从第一次用复盘全景或交易计划那天算起。"},
    "env_block": {"label": "环境或情绪不允许时开新仓", "unit": "次新开仓",
                  "params": [("labels", "前一复盘日的环境或情绪标签属于", "")],
                  "desc": "标签取复盘全景当天的系统标签(你确认改过的以你的为准)。从有复盘全景的那天算起。"},
}


def _path() -> Path:
    from services.rule_library import _mine_dir
    return Path(os.environ.get("LICAI_DISCIPLINE") or _mine_dir() / "discipline.json").expanduser()


def rules_version() -> str:
    """清单文件的修改时间; 复盘点评的缓存带上它, 改了清单旧点评就不再用。"""
    try:
        return str(_path().stat().st_mtime_ns)
    except OSError:
        return "0"


def default_rules() -> list[dict]:
    return [{"id": f"auto-{k}", "title": v["label"], "text": v["desc"], "enabled": False,
             "check": {"type": k, "params": {}}, "hint": "", "refs": []} for k, v in CHECKS.items()]


def load_rules() -> dict:
    p = _path()
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        return {"rules": list(data.get("rules") or []), "source": "file"}
    except FileNotFoundError:
        return {"rules": default_rules(), "source": "default"}
    except (OSError, ValueError) as e:
        return {"rules": default_rules(), "source": "default", "error": f"纪律清单读不了: {e}"}


def _clean_params(ctype: str, params: dict) -> dict:
    out = {}
    for key, _lab, _unit in CHECKS[ctype]["params"]:
        v = (params or {}).get(key)
        if key == "labels":
            if isinstance(v, list) and v:
                out[key] = [str(x) for x in v if str(x).strip()]
        elif v not in (None, ""):
            out[key] = float(v)
    return out


def save_rules(rules: list[dict]) -> dict:
    """校验后整份写回(先留一份 .bak)。只改 enabled / params / 标题与说明, 出处原样保留。"""
    clean = []
    for r in rules:
        rid = str(r.get("id") or "").strip()
        if not rid:
            raise ValueError("规则缺 id")
        chk = r.get("check")
        if chk:
            if chk.get("type") not in CHECKS:
                raise ValueError(f"{rid}: 不认识的核对方式 {chk.get('type')}")
            chk = {"type": chk["type"], "params": _clean_params(chk["type"], chk.get("params") or {})}
        clean.append({"id": rid, "title": str(r.get("title") or ""), "text": str(r.get("text") or ""),
                      "enabled": bool(r.get("enabled")), "check": chk or None,
                      "hint": str(r.get("hint") or ""), "refs": r.get("refs") or []})
    p = _path()
    p.parent.mkdir(parents=True, exist_ok=True)
    if p.exists():
        p.with_suffix(".json.bak").write_text(p.read_text(encoding="utf-8"), encoding="utf-8")
    p.write_text(json.dumps({"rules": clean}, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"rules": clean, "source": "file"}


def missing_params(rule: dict) -> list[str]:
    chk = rule.get("check") or {}
    meta = CHECKS.get(chk.get("type") or "")
    if not meta:
        return []
    have = chk.get("params") or {}
    return [lab for key, lab, _u in meta["params"] if have.get(key) in (None, "", [])]


# ── 重放成交 ────────────────────────────────────────────

def decisions(trades: list[dict]) -> list[dict]:
    """成交 → 决策(同一标的同一天同方向合并), 按标的重放移动平均成本, 标上:
    买入: held_before, vs_cost(低于成本为负), cost_after(买后该票持仓成本), cleared_on(之前最近一次清仓日)
    卖出: realized(卖出价/成本 - 1), cleared(这次卖完归零)"""
    agg: dict = {}
    splits = []
    for t in trades:
        if t["side"] == "SPLIT":
            splits.append(t)
            continue
        k = (t["code"], t["date"], t["side"])
        g = agg.setdefault(k, {"code": t["code"], "name": t.get("name") or t["code"], "market": t.get("market"),
                               "date": t["date"], "side": t["side"], "shares": 0.0, "amount": 0.0})
        g["shares"] += float(t.get("shares") or 0)
        g["amount"] += float(t.get("price") or 0) * float(t.get("shares") or 0)
    evs = list(agg.values()) + [{"code": s["code"], "date": s["date"], "side": "SPLIT", "ratio": float(s.get("ratio") or 1)}
                                for s in splits]
    order = {"SPLIT": 0, "B": 1, "S": 2}
    evs.sort(key=lambda e: (e["code"], e["date"], order[e["side"]]))
    state: dict = {}
    out = []
    for e in evs:
        st = state.setdefault(e["code"], {"sh": 0.0, "avg": 0.0, "cleared_on": None})
        if e["side"] == "SPLIT":
            r = e["ratio"] or 1
            st["sh"] *= r
            st["avg"] = st["avg"] / r if r else st["avg"]
            continue
        if e["shares"] <= 0:
            continue
        e["price"] = e["amount"] / e["shares"]
        if e["side"] == "B":
            held = st["sh"] > 1e-6
            e["held_before"] = held
            e["vs_cost"] = (e["price"] / st["avg"] - 1) if held and st["avg"] > 0 else None
            e["cleared_on"] = None if held else st["cleared_on"]
            tot = st["sh"] * st["avg"] + e["amount"]
            st["sh"] += e["shares"]
            st["avg"] = tot / st["sh"] if st["sh"] else 0.0
            e["cost_after"] = st["sh"] * st["avg"]
        else:
            e["realized"] = (e["price"] / st["avg"] - 1) if st["avg"] > 0 else None
            st["sh"] -= e["shares"]
            e["cleared"] = st["sh"] <= 1e-6
            if e["cleared"]:
                st["sh"], st["avg"], st["cleared_on"] = 0.0, 0.0, e["date"]
        out.append(e)
    out.sort(key=lambda e: (e["date"], order[e["side"]], e["code"]))
    return out


def _pct(v, nd=1):
    return None if v is None else round(v * 100, nd)


def _row(d: dict, detail: str) -> dict:
    return {"date": d["date"], "code": d["code"], "name": d.get("name") or d["code"], "detail": detail}


def _stats(keys: list, entries: dict) -> dict | None:
    es = [entries[k] for k in keys if k in entries]
    if not es:
        return None
    f = lambda k: [e[k] for e in es if e.get(k) is not None]  # noqa: E731
    r5, r20, ex20 = f("r5_pct"), f("r20_pct"), f("ex20_pct")
    return {"n": len(es), "n5": len(r5), "n20": len(r20),
            "mean5": round(statistics.mean(r5), 2) if r5 else None,
            "mean20": round(statistics.mean(r20), 2) if r20 else None,
            "ex20": round(statistics.mean(ex20), 2) if ex20 else None,
            "win20": round(sum(1 for x in r20 if x > 0) / len(r20), 3) if r20 else None}


# ── 各项核对: (适用的, 违反的) ─────────────────────────────

def _check(ctype: str, p: dict, ds: list[dict], ctx: dict, inwin) -> tuple[list, list, list]:
    """→ (适用对象的买入 key 列表, 违反对象的买入 key 列表, 违反明细行)。key = (code, date)。"""
    buys = [d for d in ds if d["side"] == "B"]
    ent = ctx["entries"]
    app, bad, rows = [], [], []

    def by_entry(field, thr, fmt):
        for d in buys:
            e = ent.get((d["code"], d["date"]))
            if not inwin(d["date"]) or not e or e.get(field) is None:
                continue
            app.append((d["code"], d["date"]))
            if e[field] >= thr:
                bad.append((d["code"], d["date"]))
                rows.append(_row(d, fmt(e[field])))

    if ctype == "chase_up":
        by_entry("chg_at_buy_pct", p["pct"], lambda v: f"买入时较前收 {v:+.1f}%")
    elif ctype == "buy_day_high":
        by_entry("pos_day", p["pos"] / 100, lambda v: f"买在当日区间 {v * 100:.0f}% 处")
    elif ctype == "after_run":
        by_entry("ret20_before_pct", p["pct"], lambda v: f"买入前 20 日已涨 {v:+.1f}%")
    elif ctype == "risk_high":
        by_entry("risk_decile", p["decile"], lambda v: risk_text(v, ctx.get("risk_table")))
    elif ctype == "avg_down":
        for d in buys:
            if inwin(d["date"]) and d.get("vs_cost") is not None:
                app.append((d["code"], d["date"]))
                if d["vs_cost"] <= -p["pct"] / 100:
                    bad.append((d["code"], d["date"]))
                    rows.append(_row(d, f"买入价低于持仓成本 {abs(d['vs_cost']) * 100:.1f}%"))
    elif ctype == "high_board":
        tags, prev_day, start = ctx["boards"], ctx["prev_trading_day"], ctx["boards_since"]
        for d in buys:
            if not inwin(d["date"]) or d.get("market") != "A" or not start or d["date"] <= start:
                continue
            pd = prev_day(d["date"])
            if not pd:
                continue
            app.append((d["code"], d["date"]))
            n = tags.get((pd, d["code"])) or 0
            if n >= p["boards"]:
                bad.append((d["code"], d["date"]))
                rows.append(_row(d, f"买入前一交易日 {n} 连板"))
    elif ctype == "position_cap":
        snap = ctx["snapshot_before"]
        for d in buys:
            tv = snap(d["date"]) if inwin(d["date"]) else None
            if not tv:
                continue
            app.append((d["code"], d["date"]))
            share = d["cost_after"] / tv
            if share > p["pct"] / 100:
                bad.append((d["code"], d["date"]))
                rows.append(_row(d, f"买后持仓成本 ¥{d['cost_after']:,.0f}, 占总资产 {share * 100:.0f}%"))
    elif ctype == "big_loss_exit":
        for d in ds:
            if d["side"] == "S" and inwin(d["date"]) and d.get("realized") is not None and d["realized"] < 0:
                app.append(None)
                if d["realized"] <= -p["pct"] / 100:
                    bad.append(None)
                    rows.append(_row(d, f"卖出价低于持仓成本 {abs(d['realized']) * 100:.1f}%"))
    elif ctype in ("pause_after_losses", "size_after_losses"):
        n_need = int(p["n"])
        streak, fired = 0, False
        amounts: list[float] = []
        for d in ds:
            if d["side"] == "S" and d.get("realized") is not None:
                if d["realized"] < 0:
                    streak += 1
                    if streak == n_need:
                        fired = True
                        if ctype == "pause_after_losses" and inwin(d["date"]):
                            limit = (date.fromisoformat(d["date"]) + timedelta(days=int(p["days"]))).isoformat()
                            nxt = [b for b in ds if b["side"] == "B" and d["date"] < b["date"] <= limit]
                            app.append(None)
                            if nxt:
                                bad.extend((b["code"], b["date"]) for b in nxt)
                                rows.append(_row(nxt[0], f"{d['date']} 第 {n_need} 次连续亏损卖出后 "
                                                         f"{(date.fromisoformat(nxt[0]['date']) - date.fromisoformat(d['date'])).days} 天就买入"
                                                         + (f"(之后共 {len(nxt)} 次)" if len(nxt) > 1 else "")))
                elif d["realized"] > 0:
                    streak, fired = 0, False
            elif d["side"] == "B":
                if ctype == "size_after_losses" and fired and inwin(d["date"]) and len(amounts) >= 3:
                    med = statistics.median(amounts[-10:])
                    app.append((d["code"], d["date"]))
                    if med > 0 and d["amount"] >= p["k"] * med:
                        bad.append((d["code"], d["date"]))
                        rows.append(_row(d, f"连亏 {streak} 次后买入 ¥{d['amount']:,.0f}, 是此前中位数的 {d['amount'] / med:.1f} 倍"))
                    fired = False
                amounts.append(d["amount"])
    elif ctype == "rebuy_cleared":
        for d in buys:
            if inwin(d["date"]) and d.get("cleared_on"):
                app.append((d["code"], d["date"]))
                gap = (date.fromisoformat(d["date"]) - date.fromisoformat(d["cleared_on"])).days
                if gap <= p["days"]:
                    bad.append((d["code"], d["date"]))
                    rows.append(_row(d, f"{d['cleared_on']} 清仓, {gap} 天后买回"))
    elif ctype == "same_day_round":
        sides: dict = {}
        for d in ds:
            if inwin(d["date"]):
                sides.setdefault((d["code"], d["date"]), {})[d["side"]] = d
        for k, sd in sides.items():
            if "B" not in sd:
                continue
            app.append(k)
            if len(sd) == 2:
                bad.append(k)
                rows.append(_row(sd["B"], "同一天既买又卖"))
    elif ctype == "overtrade":
        per: dict = {}
        for d in buys:
            if inwin(d["date"]):
                per.setdefault(d["date"], []).append(d)
        for day, bs in sorted(per.items()):
            ks = [(b["code"], b["date"]) for b in bs]
            app.extend(ks)
            if len(bs) > p["n"]:
                bad.extend(ks)
                rows.append({"date": day, "code": "", "name": "", "detail":
                             f"买入 {len(bs)} 次: " + "、".join(b.get("name") or b["code"] for b in bs[:6])})
    elif ctype == "unplanned":
        planned, since = ctx["planned"], ctx["plan_since"]
        for d in buys:
            if not inwin(d["date"]) or d["held_before"] or not since or d["date"] <= since:
                continue
            app.append((d["code"], d["date"]))
            if d["code"] not in planned(d["date"]):
                bad.append((d["code"], d["date"]))
                rows.append(_row(d, "前一复盘日没放进三条道, 当日也没有交易计划"))
    elif ctype == "env_block":
        labels = set(p.get("labels") or [])
        for d in buys:
            if not inwin(d["date"]) or d["held_before"]:
                continue
            env = ctx["env_before"](d["date"])
            if not env:
                continue
            app.append((d["code"], d["date"]))
            hit = [x for x in env["labels"] if x in labels]
            if hit:
                bad.append((d["code"], d["date"]))
                rows.append(_row(d, f"{env['date']} 复盘标签: {'、'.join(hit)}"))
    return app, bad, rows


# ── 上下文数据 ──────────────────────────────────────────

_er_task: "asyncio.Task | None" = None


async def prewarm() -> None:
    """启动时把买点回看算好, 第一次打开纪律账单不用等。"""
    if not any(r.get("enabled") for r in load_rules()["rules"]):
        return
    try:
        await _entries_task()
    except Exception as e:  # noqa: BLE001
        print(f"[discipline] 买点回看预热失败: {e}")


def _entries_task() -> "asyncio.Task":
    """买点回看首次要拉 K 线; 等超时只是先不等, 计算在后台跑完, 下次直接命中它的缓存。"""
    global _er_task
    if _er_task is None or _er_task.done() or _er_task.get_loop() is not asyncio.get_running_loop():
        from services import entry_review
        _er_task = asyncio.ensure_future(entry_review.build())
    return _er_task


def risk_table() -> dict | None:
    """分析插件给的各风险档历史样本外暴跌比例: {"rates": {档: 比例}, "base": 全部平均}; 没装插件为 None。"""
    from services import analyzers
    for cat in analyzers.review_catalogs().values():
        r = (cat or {}).get("risk") or {}
        if r.get("deciles"):
            return {"rates": {int(d["decile"]): d.get("crash_rate") for d in r["deciles"]}, "base": r.get("base_crash")}
    return None


def risk_text(v: int, tab: dict | None) -> str:
    """风险档是全市场当天的排名; 连同这一档历史上真正暴跌的比例一起写, 免得把排名读成概率。"""
    where = "全市场最高的 10%" if v >= 10 else f"全市场 {v * 10 - 10}%~{v * 10}% 分位"
    s = f"风险分在{where}(第 {v} 档)"
    rate = (tab or {}).get("rates", {}).get(int(v))
    if rate is not None:
        s += f", 历史上这一档 60 日内暴跌 {rate:.1%}"
        if tab.get("base") is not None:
            s += f"(全部平均 {tab['base']:.1%})"
    return s


async def _context(need: set) -> dict:
    from database import get_db
    ctx: dict = {"entries": {}, "entries_ready": True}
    if need:                    # 买点回看也给每条规则的「之后走势」用
        try:
            er = await asyncio.wait_for(asyncio.shield(_entries_task()), timeout=ER_WAIT)
            ctx["entries"] = {(e["code"], e["date"]): e for e in er.get("entries") or []}
        except asyncio.TimeoutError:
            ctx["entries_ready"] = False
        except Exception as e:  # noqa: BLE001
            print(f"[discipline] 买点回看读取失败: {e}")
    if "risk_high" in need:
        try:
            ctx["risk_table"] = risk_table()
        except Exception as e:  # noqa: BLE001
            print(f"[discipline] 风险档统计读取失败: {e}")
    db = await get_db()
    try:
        if "high_board" in need:
            cur = await db.execute("SELECT snap_date, stock_code, lb_count FROM stock_tag WHERE lb_count IS NOT NULL")
            ctx["boards"] = {(r[0], r[1]): int(r[2] or 0) for r in await cur.fetchall()}
            cur = await db.execute("SELECT DISTINCT snap_date FROM stock_tag ORDER BY snap_date")
            days = [r[0] for r in await cur.fetchall()]
            ctx["boards_since"] = days[0] if days else None

            def prev_day(d, days=days):
                import bisect
                i = bisect.bisect_left(days, d)
                return days[i - 1] if i > 0 else None
            ctx["prev_trading_day"] = prev_day
        if "position_cap" in need:
            cur = await db.execute("SELECT snap_date, total_value FROM portfolio_snapshots ORDER BY snap_date")
            snaps = [(r[0], float(r[1] or 0)) for r in await cur.fetchall()]

            def snapshot_before(d, snaps=snaps):
                prev = [v for s, v in snaps if s < d]
                return prev[-1] if prev else None
            ctx["snapshot_before"] = snapshot_before
        if need & {"unplanned", "env_block"}:
            await db.execute("CREATE TABLE IF NOT EXISTS panorama_day (date TEXT PRIMARY KEY, data TEXT NOT NULL DEFAULT '{}', updated_at REAL)")
            cur = await db.execute("SELECT date, data FROM panorama_day WHERE date GLOB '[0-9]*' ORDER BY date")
            pano = [(r[0], json.loads(r[1] or "{}")) for r in await cur.fetchall()]
            try:
                cur = await db.execute("SELECT plan_date, code FROM trade_plan WHERE side = 'BUY'")
                plans = [(r[0], r[1]) for r in await cur.fetchall()]
            except Exception:  # noqa: BLE001
                plans = []
            picks = [(d, {c for c, v in (x.get("picks") or {}).items() if (v or {}).get("lane")}) for d, x in pano]
            firsts = [d for d, s in picks if s] + [d for d, _c in plans]
            ctx["plan_since"] = min(firsts) if firsts else None

            def planned(d, picks=picks, plans=plans):
                prev = [s for pd, s in picks if pd < d]
                return (prev[-1] if prev else set()) | {c for pd, c in plans if pd == d}
            ctx["planned"] = planned

            def env_before(d, pano=pano):
                prev = [(pd, x) for pd, x in pano if pd < d and x.get("auto")]
                if not prev:
                    return None
                pd, x = prev[-1]
                labs = []
                for k in ("env", "mood"):
                    lab = ((x.get("steps") or {}).get(k) or {}).get("label") or ((x.get("auto") or {}).get(k) or {}).get("label")
                    labs += lab if isinstance(lab, list) else [lab] if lab else []
                return {"date": pd, "labels": labs}
            ctx["env_before"] = env_before
    finally:
        await db.close()
    return ctx


def label_vocab() -> list[str]:
    """复盘全景环境与情绪两步的标签, 给 env_block 选。"""
    from services.review_panorama import STEPS
    return [o for st in STEPS if st["key"] in ("env", "mood") for o in st.get("options") or []]


def window(period: str, trade_dates: list[str], today: date | None = None) -> tuple[str, str, str]:
    """period → (起, 止, 标签)。day = 最近一个有成交的日子; week / month = 本周 / 本月至今; all = 全部。"""
    today = today or date.today()
    if period == "day":
        d = max(trade_dates) if trade_dates else today.isoformat()
        return d, d, f"{d} 当日"
    if period == "week":
        s = (today - timedelta(days=today.weekday())).isoformat()
        return s, today.isoformat(), f"本周({s}起)"
    if period == "month":
        s = today.replace(day=1).isoformat()
        return s, today.isoformat(), f"本月({s}起)"
    return "0000-00-00", "9999-99-99", "全部"


async def report(period: str = "all", code: str | None = None) -> dict:
    """按纪律清单逐条核对这段时间的成交 → {period_label, rules: [...], manual: [...], pending: [...]}
    给了 code 时, 每条规则多一个 stock: 这只票被核对到的日期和违反的日期, rows 也只留这只票。"""
    from services.period_review import load_trades
    data = load_rules()
    enabled = [r for r in data["rules"] if r.get("enabled")]
    trades = await load_trades()
    ds = decisions(trades)
    start, end, label = window(period, [d["date"] for d in ds])
    inwin = lambda d: start <= d <= end  # noqa: E731
    checked = [r for r in enabled if r.get("check") and r["check"].get("type") in CHECKS and not missing_params(r)]
    ctx = await _context({r["check"]["type"] for r in checked})
    out = []
    for r in checked:
        ctype, p = r["check"]["type"], r["check"].get("params") or {}
        app, bad, rows = _check(ctype, p, ds, ctx, inwin)
        bad_keys = [k for k in bad if k]
        ok_keys = [k for k in app if k and k not in set(bad_keys)]
        uses_entries = ctype in ("chase_up", "buy_day_high", "after_run", "risk_high")
        out.append({"id": r["id"], "title": r["title"], "text": r.get("text", ""), "refs": r.get("refs") or [],
                    "type": ctype, "params": p, "unit": CHECKS[ctype]["unit"],
                    "n": len({k[1] for k in app}) if ctype == "overtrade" else len(app),
                    "n_bad": len(rows) if ctype in ("pause_after_losses", "overtrade") else len(bad),
                    "rows": sorted(rows, key=lambda x: x["date"], reverse=True)[:30],
                    "outcome": {"bad": _stats(bad_keys, ctx["entries"]), "ok": _stats(ok_keys, ctx["entries"])},
                    "waiting": uses_entries and not ctx["entries_ready"]})
        if code:
            mine = lambda ks: sorted({k[1] for k in ks if isinstance(k, tuple) and len(k) > 1 and k[0] == code})  # noqa: E731
            o = out[-1]
            vio = set(mine(bad)) | {x["date"] for x in o["rows"] if x.get("code") == code}
            o["rows"] = [x for x in o["rows"] if x.get("code") == code or (not x.get("code") and x["date"] in vio)]
            o["stock"] = {"applied": sorted(set(mine(app)) | vio), "violated": sorted(vio)}
    return {"period": period, "period_label": label, "start": start, "end": end,
            "n_decisions": sum(1 for d in ds if inwin(d["date"])),
            "rules": out,
            "manual": [{"id": r["id"], "title": r["title"], "text": r.get("text", ""), "refs": r.get("refs") or []}
                       for r in enabled if not r.get("check")],
            "pending": [{"id": r["id"], "title": r["title"], "missing": missing_params(r)}
                        for r in enabled if r.get("check") and missing_params(r)],
            "has_list": data["source"] == "file", "n_enabled": len(enabled)}


def facts_for_prompt(rep: dict) -> str:
    """给复盘模型的事实块: 每条纪律的核对结果, 以及需要它对照的那几条。"""
    lines = [f"【纪律核对({rep['period_label']}, 程序逐笔核对的事实, 引用时写规则编号)】"]
    for r in rep["rules"]:
        lines.append(f"  [{r['id']}] {r['title']}: 适用 {r['n']} {r['unit']}, 违反 {r['n_bad']}")
        for x in r["rows"][:5]:
            lines.append(f"      {x['date']} {x['name']} {x['detail']}")
        o = r["outcome"]
        if o.get("bad") and o.get("ok") and o["bad"].get("mean20") is not None and o["ok"].get("mean20") is not None:
            lines.append(f"      之后 20 日: 违反的平均 {o['bad']['mean20']:+.2f}%({o['bad']['n20']} 次) / 遵守的 {o['ok']['mean20']:+.2f}%({o['ok']['n20']} 次)")
    if rep["manual"]:
        lines.append("【需要你对照的纪律(成交里没法机械核对; 有对应行为才写, 没有就不写)】")
        lines += [f"  [{r['id']}] {r['title']}: {r['text'][:120]}" for r in rep["manual"]]
    return "\n".join(lines)
