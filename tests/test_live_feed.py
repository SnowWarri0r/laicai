from services import live_feed as lf

ITEMS = [
    {"time": "2026-07-01 10:00", "text": "甲线走强", "plate": "", "auto": True,
     "stocks": [{"code": "000001", "name": "丙", "pct": -2.8}, {"code": "600000", "name": "乙", "pct": 10.01}]},
    {"time": "2026-07-01 09:40", "text": "人工点评", "plate": "算力", "auto": False, "stocks": []},
]


def test_mentions_by_stock_list():
    assert [x["text"] for x in lf.mentions(ITEMS, "sh600000")] == ["甲线走强"]
    assert lf.mentions(ITEMS, "300750") == []


def test_brief_puts_focus_first():
    b = lf.brief(ITEMS[0], "600000")
    assert b["stocks"] == ["乙 +10.01%", "丙 -2.80%"] and b["auto"] is True
    b2 = lf.brief(ITEMS[1])
    assert b2 == {"time": "2026-07-01 09:40", "text": "人工点评", "plate": "算力"}
