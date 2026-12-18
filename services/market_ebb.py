"""盘中情绪帧差: 每 5 分钟拍一帧全市场涨跌停盘面, 记退潮与回暖两个方向的变化、几条绝对水位的首次越线, 以及主线切换频率。
只陈述市场在这段时间里发生了什么, 不推断后市。

口径(和标定脚本一致): 涨停池系(同花顺为主、东财兜底, 见 limit_pools), 排除 ST、北交所、N/C 开头的新股。
「高标」= 昨天 2 连板以上(昨日涨停池的昨日连板数)。帧按 5 分钟采样, 「之前」指当天更早的帧。
  跌停         当前封在跌停价的家数
  炸板率       炸板家数 / (涨停 + 炸板), 涨停 + 炸板 不到 MIN_EVER 家时不算
  高标大跌     高标今天跌过 7% 的家数(当天累计)
  高标回封     高标之前在炸板池、现在回到涨停池(当天累计)
  高标深水翻红 高标之前跌过 7%、现在涨幅 ≥ 0(当天累计)
  地天板       之前在跌停池、现在在涨停池(逐只)
  昨日涨停溢价 昨日涨停股(昨日涨停池, 不少于 MIN_PREV 家)当前平均涨幅
  主线         涨停家数最多的行业(东财行业), 至少 LEAD_MIN 家且严格多于第二名; 打平时沿用上一帧的主线

阈值按 2024-07 ~ 2026-12 全市场 5 分钟 K 线还原的逐格家数标定(每月天数 = 达到的交易日占比 × 21):
  15 分钟内    跌停增 ≥ 15 家 1.2 · 炸板率升 ≥ 20 个百分点 1.3 · 高标大跌新增 ≥ 3 家 1.4
               跌停减 ≥ 10 家 1.1 · 炸板率降 ≥ 15 个百分点 1.8 · 高标回封新增 ≥ 3 家 1.8 · 高标深水翻红新增 ≥ 2 家 1.1
  9:45 起首次  跌停 ≥ 50 家 1.3 · 炸板率 ≥ 55% 1.3 · 昨日涨停溢价 ≤ -1.5% 1.2
  地天板       出现 1 只 1.8
  主线         最近 12 帧(约 1 小时)切换 ≥ 3 次 2.2
"""
from __future__ import annotations

LAG_MIN = 15
DT_JUMP = 15
ZBL_JUMP = 20.0
CRASH_JUMP = 3
DT_DROP = 10
ZBL_DROP = 15.0
RESEAL_JUMP = 3
REPAIR_JUMP = 2
DT_LEVEL = 50
ZBL_LEVEL = 55.0
PREM_LEVEL = -1.5
LEVEL_FROM = 585          # 9:45 起才看绝对水位, 避开开盘初段小分母
ROT_FRAMES = 12
ROT_SWITCHES = 3
MIN_EVER = 15
MIN_PREV = 10
LEAD_MIN = 3
CRASH_PCT = -7.0
HIGH_LB = 2

_days: dict[str, dict] = {}   # 日期 → 当天状态(帧序列与各类累计集合)


def _keep(code: str, name: str) -> bool:
    code = str(code)
    if code.startswith(("4", "8", "92")):
        return False
    name = str(name or "")
    return "ST" not in name.upper() and not name.startswith(("N", "C"))


def _rows(rows) -> list[dict]:
    return [r for r in rows or [] if _keep(r.get("code"), r.get("name"))]


def _fetch_sync(d8: str) -> dict | None:
    from services.limit_pools import fetch, fill_industry
    p = fetch(d8)
    if p["zt"] is None and p["dt"] is None and p["prev"] is None:
        return None
    zt, zb, dt, prev = _rows(p["zt"]), _rows(p["zb"]), _rows(p["dt"]), _rows(p["prev"])
    fill_industry(zt)
    ind: dict[str, int] = {}
    for r in zt:
        if r.get("industry"):
            ind[r["industry"]] = ind.get(r["industry"], 0) + 1
    pcts = [r["pct"] for r in prev if r.get("pct") is not None]
    return {"zt": {r["code"]: r["name"] for r in zt}, "zb": {r["code"]: r["name"] for r in zb},
            "dt": {r["code"]: r["name"] for r in dt},
            "prev": {r["code"]: (r["name"], r.get("prev_lb") or 0, r.get("pct")) for r in prev},
            "prem": round(sum(pcts) / len(pcts), 2) if len(pcts) >= MIN_PREV else None, "ind": ind}


def zbl(frame: dict) -> float | None:
    ever = frame["zt"] + frame["zb"]
    return frame["zb"] / ever * 100 if ever >= MIN_EVER else None


def _session(t: int) -> int:
    return 0 if t <= 690 else 1


def base_frame(frames: list[dict], t: int) -> dict | None:
    """同一个半场里、至少 LAG_MIN 分钟前的最近一帧。"""
    for f in reversed(frames):
        if f["t"] <= t - LAG_MIN and _session(f["t"]) == _session(t):
            return f
    return None


def _jump(out: list, kind: str, prev: dict, cur: dict, field: str, k: int, names: list) -> None:
    d = cur.get(field, 0) - prev.get(field, 0)
    if d >= k:
        out.append({"kind": kind, "prev": prev.get(field, 0), "cur": cur.get(field, 0), "delta": d, "names": names})


def deltas(prev: dict, cur: dict) -> list[dict]:
    """两帧之差 → 达到阈值的事件(纯函数)。cur 的 *_new 是这段时间里新出现的名字。"""
    out = []
    d = cur["dt"] - prev["dt"]
    if d >= DT_JUMP:
        out.append({"kind": "dt", "prev": prev["dt"], "cur": cur["dt"], "delta": d})
    if -d >= DT_DROP:
        out.append({"kind": "dt_drop", "prev": prev["dt"], "cur": cur["dt"], "delta": -d})
    a, b = zbl(prev), zbl(cur)
    if a is not None and b is not None:
        zz = {"prev": round(a, 1), "cur": round(b, 1), "zt": cur["zt"], "zb": cur["zb"]}
        if b - a >= ZBL_JUMP:
            out.append({"kind": "zbl", "delta": round(b - a, 1)} | zz)
        if a - b >= ZBL_DROP:
            out.append({"kind": "zbl_drop", "delta": round(a - b, 1)} | zz)
    _jump(out, "crash", prev, cur, "crash_n", CRASH_JUMP, cur.get("crash_new") or [])
    _jump(out, "reseal", prev, cur, "reseal_n", RESEAL_JUMP, cur.get("reseal_new") or [])
    _jump(out, "repair", prev, cur, "repair_n", REPAIR_JUMP, cur.get("repair_new") or [])
    return out


def levels(frame: dict, fired: set) -> list[dict]:
    """9:45 起绝对水位的首次越线(每项每天一次; fired 为当天已记过的项, 本函数会写入)。"""
    if frame["t"] < LEVEL_FROM:
        return []
    out = []
    r = zbl(frame)
    prem = frame.get("prem")
    for kind, hit, val in (("dt_level", frame["dt"] >= DT_LEVEL, frame["dt"]),
                           ("zbl_level", r is not None and r >= ZBL_LEVEL, None if r is None else round(r, 1)),
                           ("prem_level", prem is not None and prem <= PREM_LEVEL, prem)):
        if hit and kind not in fired:
            fired.add(kind)
            out.append({"kind": kind, "cur": val, "zt": frame["zt"], "zb": frame["zb"]})
    return out


def leader_of(ind: dict[str, int], prev: str | None) -> str | None:
    top = sorted(ind.items(), key=lambda x: -x[1])[:2]
    if top and top[0][1] >= LEAD_MIN and (len(top) == 1 or top[0][1] > top[1][1]):
        return top[0][0]
    return prev


def rotation(frames: list[dict]) -> dict | None:
    """最近 ROT_FRAMES 帧(各与前一帧比)里主线切换次数达到 ROT_SWITCHES → 事件(带切换轨迹)。"""
    win = frames[-ROT_FRAMES - 1:]
    path, n = [], 0
    for f in win:
        x = f.get("leader")
        if not x:
            continue
        if path and path[-1] != x:
            n += 1
        if not path or path[-1] != x:
            path.append(x)
    if n < ROT_SWITCHES:
        return None
    return {"kind": "rotation", "delta": n, "path": path, "from": hm(win[0]["t"])}


def _state(date: str) -> dict:
    for k in [k for k in _days if k != date]:
        _days.pop(k, None)
    return _days.setdefault(date, {"frames": [], "crashed": {}, "repaired": {}, "resealed": {}, "ditian": {},
                                   "zb_seen": set(), "dt_seen": set(), "fired": set()})


def _new(store: dict, items: dict) -> dict:
    fresh = {c: v for c, v in items.items() if c not in store}
    store.update(fresh)
    return fresh


async def snapshot(date: str, t: int) -> dict | None:
    """拍一帧并存进当天序列; 同一分钟只拍一次。"""
    import asyncio
    s = _state(date)
    frames = s["frames"]
    if frames and frames[-1]["t"] == t:
        return frames[-1]
    raw = await asyncio.to_thread(_fetch_sync, date.replace("-", ""))
    if raw is None:
        return None
    high = {c: v for c, v in raw["prev"].items() if v[1] >= HIGH_LB}

    def lab(c: str) -> str:
        name, lb, pct = high[c]
        return f"{name}({pct:+.1f}%, 昨日{lb}连板)" if pct is not None else f"{name}(昨日{lb}连板)"

    # 先拿「之前的帧」判定回封 / 地天 / 翻红, 再把本帧并进累计集合
    reseal = _new(s["resealed"], {c: lab(c) for c in raw["zt"] if c in high and c in s["zb_seen"]})
    ditian = _new(s["ditian"], {c: raw["zt"][c] for c in raw["zt"] if c in s["dt_seen"]})
    repair = _new(s["repaired"], {c: lab(c) for c in s["crashed"] if c in high and (high[c][2] if high[c][2] is not None else -1) >= 0})
    crash = _new(s["crashed"], {c: lab(c) for c, v in high.items() if v[2] is not None and v[2] <= CRASH_PCT})
    s["zb_seen"] |= set(raw["zb"])
    s["dt_seen"] |= set(raw["dt"])
    leader = leader_of(raw["ind"], frames[-1].get("leader") if frames else None)
    frame = {"t": t, "zt": len(raw["zt"]), "zb": len(raw["zb"]), "dt": len(raw["dt"]),
             "crash_n": len(s["crashed"]), "crash_new": list(crash.values()),
             "reseal_n": len(s["resealed"]), "reseal_new": list(reseal.values()),
             "repair_n": len(s["repaired"]), "repair_new": list(repair.values()),
             "ditian_new": [{"code": c, "name": n} for c, n in ditian.items()],
             "prem": raw["prem"], "leader": leader, "leader_n": raw["ind"].get(leader, 0) if leader else 0}
    frames.append(frame)
    return frame


def window_events(date: str, frame: dict) -> list[dict]:
    """当前帧的全部事件: 对 15 分钟前那帧的帧差(带这段时间新出现的名字)、水位首次越线、地天板、主线切换。"""
    s = _state(date)
    frames = s["frames"]
    evs = []
    base = base_frame(frames[:-1], frame["t"])
    if base:
        span = [f for f in frames if base["t"] < f["t"] <= frame["t"]]
        names = {k: [n for f in span for n in f.get(k) or []] for k in ("crash_new", "reseal_new", "repair_new")}
        for e in deltas(base, {**frame, **names}):
            e["from"], e["to"] = hm(base["t"]), hm(frame["t"])
            evs.append(e)
    for e in levels(frame, s["fired"]):
        e["to"] = hm(frame["t"])
        evs.append(e)
    for d in frame.get("ditian_new") or []:
        evs.append({"kind": "ditian", "code": d["code"], "name": d["name"], "to": hm(frame["t"])})
    r = rotation(frames)
    if r:
        r["to"] = hm(frame["t"])
        evs.append(r)
    return evs


def hm(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"
