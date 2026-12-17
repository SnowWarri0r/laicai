from datetime import datetime, timedelta, timezone

from services import ask_evidence as ae

NOW = datetime(2026, 12, 15, 21, 0, tzinfo=timezone(timedelta(hours=8)))


def test_tiers_and_skip():
    assert ae.tier_of("get_quote") == "fact"
    assert ae.tier_of("search_rule_library") == "rule" and ae.tier_of("get_stock_notes") == "rule"
    assert ae.tier_of("get_news") == "opinion"
    assert ae.extract("calc", {}, {"result": 1}, NOW) is None and ae.extract("web_search", {}, {}, NOW) is None


def test_as_of_from_various_keys():
    it = ae.extract("get_trend", {"code": "002164"}, {"code": "002164", "name": "宁波东力", "last_date": "2026-12-15"},
                    NOW, closed_day="2026-12-15")
    assert it["entity"] == "宁波东力(002164)" and it["as_of"] == "2026-12-15" and not it["stale"]
    it = ae.extract("get_market_sentiment", {}, {"统计交易日": "12-15(周二)"}, NOW, closed_day="2026-12-15")
    assert it["as_of"] == "2026-12-15" and it["entity"] == ""
    it = ae.extract("get_news", {"code": "002164"}, {"latest_time": "2026-12-10 17:01:00"}, NOW, closed_day="2026-12-15")
    assert it["as_of"] == "2026-12-10 17:01" and it["stale"] and it["tier"] == "opinion"
    it = ae.extract("get_quote", {"code": "002164"}, {"code": "002164", "name": "宁波东力", "price": 25.27}, NOW)
    assert it["as_of"] == "2026-12-15 21:00"
    it = ae.extract("get_trend", {}, {"daily_pct": [{"date": "2026-12-12"}]}, NOW, closed_day="2026-12-15")
    assert it["as_of"] == "2026-12-12" and it["stale"]


def test_rule_never_stale_and_errors():
    it = ae.extract("search_rule_library", {"query": "炸板"}, {"query": "炸板", "date": "2026-01-01"}, NOW, closed_day="2026-12-15")
    assert not it["stale"] and it["entity"] == "炸板"
    it = ae.extract("get_abnormal_move", {"code": "002164"}, {"error": "TDX 数据源未启用"}, NOW)
    assert it["ok"] is False and it["err"].startswith("TDX") and it["entity"] == "002164"


def test_merge_keeps_last_per_tool_entity():
    acc = []
    a = {"tool": "get_quote", "entity": "甲", "as_of": "1"}
    b = {"tool": "get_quote", "entity": "甲", "as_of": "2"}
    c = {"tool": "get_trend", "entity": "甲", "as_of": "1"}
    assert ae.merge(acc, [a, None, c]) == [a, c]
    ae.merge(acc, [b])
    assert acc == [b, c]


def test_last_closed_day():
    assert ae.last_closed_day(datetime(2026, 12, 15, 21, 0, tzinfo=timezone(timedelta(hours=8)))) == "2026-12-15"
    assert ae.last_closed_day(datetime(2026, 12, 15, 10, 0, tzinfo=timezone(timedelta(hours=8)))) == "2026-12-14"
    assert ae.last_closed_day(datetime(2026, 12, 13, 10, 0, tzinfo=timezone(timedelta(hours=8)))) == "2026-12-11"
