import asyncio
import json

from services import note_checks as nc
from services import stock_notes as sn


def test_normalize_filters_and_describes():
    out = nc.normalize([
        {"kind": "falsify", "field": "price", "op": "<", "value": "12.3"},
        {"kind": "verify", "field": "ma", "op": ">", "n": 20, "desc": "站上 20 日线"},
        {"kind": "falsify", "field": "ma", "op": "<", "n": 3},           # 均线天数太短
        {"kind": "falsify", "field": "pct", "op": "<", "value": -50},    # 超范围
        {"kind": "x", "field": "price", "op": "<", "value": 1},
        {"kind": "verify", "field": "close", "op": ">=", "value": 9},
        {"kind": "verify", "field": "close", "op": ">=", "value": 10},   # 超过 3 条
    ])
    assert [c["field"] for c in out] == ["price", "ma", "close"]
    assert out[0]["desc"] == "现价 < 12.3 元" and out[1]["desc"] == "站上 20 日线"
    assert nc.normalize("bad") == [] and nc.parse("not json") == []


def test_evaluate():
    q = {"price": 11.9, "change_pct": -6.2}
    assert nc.evaluate({"field": "price", "op": "<", "value": 12.3}, q, None, False) == "现价 11.9"
    assert nc.evaluate({"field": "close", "op": "<", "value": 12.3}, q, None, False) is None
    assert nc.evaluate({"field": "close", "op": "<", "value": 12.3}, q, None, True) == "收盘 11.9"
    assert nc.evaluate({"field": "pct", "op": "<=", "value": -5}, q, None, False) == "涨跌幅 -6.20%"
    assert nc.evaluate({"field": "ma", "op": "<", "n": 5}, q, [13, 13, 13, 13, 12], False).startswith("现价 11.9, 5 日均线 12.80")
    assert nc.evaluate({"field": "ma", "op": "<", "n": 5}, q, [13, 13], False) is None
    assert nc.evaluate({"field": "price", "op": "<", "value": 12.3}, {}, None, False) is None


def test_validate_keeps_checks_for_conclusions():
    msgs = {1: {"content": "跌破十二块三就说明这波结束了, 先按震荡看", "session_id": 7, "date": "2026-12-15"}}
    out = {"notes": [{"code": "002164", "name": "宁波东力", "kind": "结论", "text": "截至2026-12-15 按震荡看待",
                      "msg": 1, "quote": "跌破十二块三就说明这波结束了", "valid_days": 10,
                      "falsify_if": "跌破支撑", "checks": [{"kind": "falsify", "field": "price", "op": "<", "value": 12.3}]}]}
    notes, _, dropped = sn.validate(out, msgs, {7: "002164 宁波东力"}, {})
    assert not dropped
    assert json.loads(notes[0]["checks"])[0]["value"] == 12.3


def test_validity_shows_checks_and_hits():
    r = {"kind": "结论", "review_by": "2027-01-01", "falsify_if": "跌破支撑",
         "checks": json.dumps([{"kind": "falsify", "field": "price", "op": "<", "value": 12.3, "desc": "现价 < 12.3 元"}]),
         "check_hit": json.dumps([{"i": 0, "kind": "falsify", "desc": "现价 < 12.3 元", "actual": "现价 11.9", "date": "2026-12-16"}])}
    v = sn._validity(r, "2026-12-16")
    assert "盯盘员核对: 推翻条件「现价 < 12.3 元」" in v and "【2026-12-16 推翻条件已触发: 现价 < 12.3 元(现价 11.9)" in v


def test_watcher_records_hit_once(monkeypatch):
    from services import watcher
    import services.market_data as md
    note = {"id": 5, "code": "002164", "name": "宁波东力", "kind": "结论", "text": "按震荡看", "said_on": "2026-12-15",
            "falsify_if": "", "checks": json.dumps([{"kind": "falsify", "field": "price", "op": "<", "value": 30, "desc": "现价 < 30 元"}]),
            "check_hit": ""}
    hits, recorded = [], []

    async def entries(code="", status="active"):
        return [{**note, "check_hit": json.dumps(hits)}]

    async def add_hit(eid, hit):
        hits.append(hit)

    async def quotes(codes):
        return {"002164": {"price": 25.27, "change_pct": -1.4}}

    async def record(fs, date=None):
        recorded.extend(fs)
        return fs

    monkeypatch.setattr(sn, "entries", entries)
    monkeypatch.setattr(sn, "add_hit", add_hit)
    monkeypatch.setattr(md, "get_realtime_quotes", quotes)
    monkeypatch.setattr(watcher, "record", record)
    monkeypatch.setattr(watcher, "note", lambda s: None)
    out = asyncio.run(watcher.check_note_checks())
    assert out[0]["key"] == "note_check::5::0" and out[0]["level"] == "warn"
    assert "推翻条件已触发: 现价 < 30 元(现价 25.27)" in out[0]["summary"]
    try:
        asyncio.run(watcher.check_note_checks())
        raise AssertionError("命中过的条件不该再核对")
    except watcher.Skip:
        pass
