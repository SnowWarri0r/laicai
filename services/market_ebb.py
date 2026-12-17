"""盘中情绪退潮帧差: 每 5 分钟拍一帧全市场 跌停家数 / 涨停与炸板家数 / 昨日连板股大跌家数,
与 15 分钟前那帧比, 增量达到阈值就记一条。只陈述市场在这段时间里发生了什么, 不推断后市。

口径(和标定脚本一致): 涨停池系(同花顺为主、东财兜底, 见 limit_pools), 排除 ST、北交所、N/C 开头的新股。
  跌停   当前封在跌停价的家数
  炸板率 炸板家数 / (涨停 + 炸板), 涨停 + 炸板 不到 MIN_EVER 家时不算
  高标大跌 昨天 2 连板以上、今天盘中跌过 7% 的家数(当天累计, 见过一次就算)

阈值按 2024-06 ~ 2026-12 全市场 5 分钟 K 线还原的逐格家数标定, 每项平均每月约 1 天达到:
  15 分钟跌停增 ≥ 15 家 1.2 天/月, 炸板率升 ≥ 20 个百分点 1.3 天/月, 高标大跌新增 ≥ 3 家 1.4 天/月。
"""
from __future__ import annotations

LAG_MIN = 15
DT_JUMP = 15
ZBL_JUMP = 20.0
CRASH_JUMP = 3
MIN_EVER = 15
CRASH_PCT = -7.0
HIGH_LB = 2

_frames: dict[str, list[dict]] = {}      # 日期 → 当天各帧(按时间)
_crashed: dict[str, dict[str, str]] = {}  # 日期 → 当天见过的高标大跌 {代码: 名称}


def _keep(code: str, name: str) -> bool:
    code = str(code)
    if code.startswith(("4", "8", "92")):
        return False
    name = str(name or "")
    return "ST" not in name.upper() and not name.startswith(("N", "C"))


def _rows(rows) -> list[dict]:
    return [r for r in rows or [] if _keep(r.get("code"), r.get("name"))]


def _fetch_sync(d8: str) -> dict | None:
    from services.limit_pools import fetch
    p = fetch(d8)
    if p["zt"] is None and p["dt"] is None and p["prev"] is None:
        return None
    crash = {}
    for r in _rows(p["prev"]):
        if r.get("pct") is not None and (r.get("prev_lb") or 0) >= HIGH_LB and r["pct"] <= CRASH_PCT:
            crash[r["code"]] = f"{r['name']}({r['pct']:+.1f}%, 昨日{r['prev_lb']}连板)"
    return {"zt": len(_rows(p["zt"])), "zb": len(_rows(p["zb"])), "dt": len(_rows(p["dt"])), "crash": crash,
            "dt_names": [str(r.get("name")) for r in _rows(p["dt"])][:200]}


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


def deltas(prev: dict, cur: dict) -> list[dict]:
    """两帧之差 → 达到阈值的事件(纯函数)。帧 = {t, zt, zb, dt, crash_n, crash_new}。"""
    out = []
    d = cur["dt"] - prev["dt"]
    if d >= DT_JUMP:
        out.append({"kind": "dt", "prev": prev["dt"], "cur": cur["dt"], "delta": d})
    a, b = zbl(prev), zbl(cur)
    if a is not None and b is not None and b - a >= ZBL_JUMP:
        out.append({"kind": "zbl", "prev": round(a, 1), "cur": round(b, 1), "delta": round(b - a, 1),
                    "zt": cur["zt"], "zb": cur["zb"]})
    c = cur["crash_n"] - prev["crash_n"]
    if c >= CRASH_JUMP:
        out.append({"kind": "crash", "prev": prev["crash_n"], "cur": cur["crash_n"], "delta": c,
                    "names": cur.get("crash_new") or []})
    return out


async def snapshot(date: str, t: int) -> dict | None:
    """拍一帧并存进当天序列; 同一分钟只拍一次。"""
    import asyncio
    frames = _frames.setdefault(date, [])
    if frames and frames[-1]["t"] == t:
        return frames[-1]
    for k in [k for k in _frames if k != date]:
        _frames.pop(k, None)
        _crashed.pop(k, None)
    raw = await asyncio.to_thread(_fetch_sync, date.replace("-", ""))
    if raw is None:
        return None
    seen = _crashed.setdefault(date, {})
    new = [v for k, v in raw["crash"].items() if k not in seen]
    seen.update(raw["crash"])
    frame = {"t": t, "zt": raw["zt"], "zb": raw["zb"], "dt": raw["dt"], "crash_n": len(seen),
             "crash_new": new}
    frames.append(frame)
    return frame


def window_events(date: str, frame: dict) -> list[dict]:
    """当前帧对 15 分钟前那帧的事件; 新增高标大跌带上这段时间里新出现的名字。"""
    frames = _frames.get(date) or []
    base = base_frame(frames[:-1], frame["t"])
    if not base:
        return []
    names = [n for f in frames if base["t"] < f["t"] <= frame["t"] for n in f.get("crash_new") or []]
    evs = deltas(base, {**frame, "crash_new": names})
    for e in evs:
        e["from"], e["to"] = hm(base["t"]), hm(frame["t"])
    return evs


def hm(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"
