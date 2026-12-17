"""档案结论的可核对条件: 把「推翻条件 / 验证条件」里能用行情直接判定的部分写成结构化条件,
盯盘员在交易日逐条核对, 命中就记一条发现并标在档案条目上, 下次引用这条结论时先核对。

条件 = {"kind": "falsify" | "verify", "field": 字段, "op": "<" | ">" | "<=" | ">=", "value": 数, "n": 均线天数, "desc": 一句话}
  price  现价(盘中即判)              value = 价位
  close  收盘价(15:05 之后才判)      value = 价位
  pct    当日涨跌幅 %(盘中即判)      value = 百分数
  ma     现价相对 n 日均线(仅 A 股)  op "<" = 在均线下方, ">" = 在均线上方; 不用 value
判不了的条件(题材地位、基本面变化等)留在 falsify_if 文字里, 不写成结构化条件。
"""
from __future__ import annotations

import json

FIELDS = ("price", "close", "pct", "ma")
OPS = ("<", ">", "<=", ">=")
KINDS = ("falsify", "verify")
MAX_CHECKS = 3
DESC_MAX = 40
KIND_CN = {"falsify": "推翻条件", "verify": "验证条件"}
FIELD_CN = {"price": "现价", "close": "收盘价", "pct": "当日涨跌幅", "ma": "现价"}


def normalize(raw) -> list[dict]:
    """模型给的条件 → 校验过的条件列表; 字段不全或超范围的丢掉。"""
    out = []
    if not isinstance(raw, list):
        return out
    for c in raw:
        if not isinstance(c, dict):
            continue
        kind, field, op = str(c.get("kind") or ""), str(c.get("field") or ""), str(c.get("op") or "")
        if kind not in KINDS or field not in FIELDS or op not in OPS:
            continue
        item = {"kind": kind, "field": field, "op": op}
        if field == "ma":
            try:
                n = int(c.get("n"))
            except (TypeError, ValueError):
                continue
            if not 5 <= n <= 250:
                continue
            item["n"] = n
        else:
            try:
                v = float(c.get("value"))
            except (TypeError, ValueError):
                continue
            if field == "pct" and not -30 <= v <= 30 or field != "pct" and v <= 0:
                continue
            item["value"] = v
        item["desc"] = str(c.get("desc") or "").strip()[:DESC_MAX] or describe(item)
        out.append(item)
        if len(out) >= MAX_CHECKS:
            break
    return out


def parse(text) -> list[dict]:
    try:
        return normalize(json.loads(text or "[]"))
    except ValueError:
        return []


def describe(c: dict) -> str:
    if c["field"] == "ma":
        return f"现价{'跌破' if c['op'] in ('<', '<=') else '站上'} {c['n']} 日均线"
    unit = "%" if c["field"] == "pct" else " 元"
    return f"{FIELD_CN[c['field']]} {c['op']} {c['value']:g}{unit}"


def _cmp(a: float, op: str, b: float) -> bool:
    return a < b if op == "<" else a > b if op == ">" else a <= b if op == "<=" else a >= b


def evaluate(c: dict, quote: dict, closes: list[float] | None, after_close: bool) -> str | None:
    """命中返回实际值的说明, 没命中或判不了返回 None(纯函数)。closes = 近 n 日收盘价(含今天)。"""
    price = quote.get("price")
    if not price:
        return None
    if c["field"] == "close":
        if not after_close:
            return None
        return f"收盘 {price:g}" if _cmp(price, c["op"], c["value"]) else None
    if c["field"] == "price":
        return f"现价 {price:g}" if _cmp(price, c["op"], c["value"]) else None
    if c["field"] == "pct":
        pct = quote.get("change_pct")
        return f"涨跌幅 {pct:+.2f}%" if pct is not None and _cmp(pct, c["op"], c["value"]) else None
    n = c["n"]
    if not closes or len(closes) < n:
        return None
    ma = sum(closes[-n:]) / n
    return f"现价 {price:g}, {n} 日均线 {ma:.2f}" if _cmp(price, c["op"], ma) else None
