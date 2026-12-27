"""盯盘员的发现: 页面顶部列表读取 / 收起。检测循环在 services/watcher.py 的 watcher_loop。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from services import watcher

router = APIRouter(prefix="/api/watch", tags=["watch"])


@router.get("/findings")
async def findings(date: str = "", include_dismissed: bool = False):
    """date 空 = 今天(北京时间)。默认只返回没收起的; include_dismissed=true 连收起的一起返回(dismissed 字段区分)。"""
    return await watcher.list_findings(date or None, include_dismissed)


@router.post("/findings/{finding_id}/dismiss")
async def dismiss(finding_id: int):
    if not await watcher.dismiss(finding_id):
        raise HTTPException(404, "没有这条发现")
    return {"ok": True}


@router.post("/findings/{finding_id}/undismiss")
async def undismiss(finding_id: int):
    if not await watcher.undismiss(finding_id):
        raise HTTPException(404, "没有这条发现")
    return {"ok": True}


@router.post("/findings/{finding_id}/act")
async def act(finding_id: int):
    """执行提醒上的操作(导入当日成交 / 按券商同步现金 / 按交割单写入) → {ok, message}; 没有这条 404。"""
    r = await watcher.act(finding_id)
    if r.get("error"):
        raise HTTPException(404, r["error"])
    return r


@router.post("/run/{detector}")
async def run_detector(detector: str):
    """手动重跑一个检测器(不看时间窗) → 该检测器最新的运行记录(同 /health 的 detectors 元素); 不认识的 id 404。"""
    r = await watcher.rerun(detector)
    if r.get("error"):
        raise HTTPException(404, r["error"])
    return r


@router.post("/findings/{finding_id}/dig")
async def dig(finding_id: int):
    """让盯盘员派子 agent 查这条发现的原因(跳过自动判定与每日上限)。{status} 或 404/400。"""
    from services import watch_dig
    r = await watch_dig.dig_now(finding_id)
    if r.get("error") == "没有这条发现":
        raise HTTPException(404, r["error"])
    if r.get("error"):
        raise HTTPException(400, r["error"])
    return r


@router.get("/outcomes")
async def outcomes():
    """各检测器提醒之后的涨跌统计(services/watch_outcome.py)。"""
    from services.watch_outcome import stats
    return await stats()


@router.get("/rules")
async def rules(refresh: int = 0):
    """规则监控看板(services/rule_watch.py), 缓存 1 分钟; refresh=1 立即重算。"""
    from services.rule_watch import board
    return await board(bool(refresh))


@router.get("/health")
async def health():
    """盯盘员自检: {checked_at, problems: [{who, text}], detectors: [{detector, label, window, last_at, outcome, note, alert, problem, ...}]}"""
    from services.watch_health import status
    return await status()
