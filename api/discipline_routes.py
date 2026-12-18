"""交易纪律接口。见 services/discipline.py。"""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from services import discipline as dc

router = APIRouter(prefix="/api/discipline", tags=["discipline"])


class RulesIn(BaseModel):
    rules: list


@router.get("/rules")
async def get_rules():
    """纪律清单 + 可选的核对方式。source=default 表示本机还没有清单, 给的是全部未启用的通用条目。"""
    data = dc.load_rules()
    return {**data,
            "checks": {k: {"label": v["label"], "unit": v["unit"], "desc": v["desc"],
                           "params": [{"key": key, "label": lab, "unit": unit} for key, lab, unit in v["params"]]}
                       for k, v in dc.CHECKS.items()},
            "labels": dc.label_vocab()}


@router.put("/rules")
async def put_rules(body: RulesIn):
    try:
        return dc.save_rules(body.rules)
    except ValueError as e:
        raise HTTPException(400, str(e))


@router.get("/report")
async def get_report(period: str = "all"):
    """按纪律清单核对 period(day/week/month/all)内的成交。"""
    return await dc.report(period if period in ("day", "week", "month", "all") else "all")
