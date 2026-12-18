from services import watch_outcome as w

DAYS = ["2026-12-14", "2026-12-15", "2026-12-16", "2026-12-17"]


def test_target_of():
    assert w.target_of({"detector": "notice", "code": "600000"}) == "600000"
    assert w.target_of({"detector": "market_ebb", "code": ""}) == w.MKT
    assert w.target_of({"detector": "market_ebb", "code": "600001"}) == "600001"     # 地天板挂个股
    assert w.target_of({"detector": "fresh_buy", "code": "600000"}) is None
    assert w.target_of({"detector": "funds", "code": "HK.00700"}) is None


def test_anchor_of():
    assert w.anchor_of("2026-12-16T10:05:00+08:00", "2026-12-16", DAYS) == ("2026-12-16", "10:05")
    assert w.anchor_of("2026-12-16T08:30:00+08:00", "2026-12-16", DAYS) == ("2026-12-15", "")
    assert w.anchor_of("2026-12-16T16:45:00+08:00", "2026-12-16", DAYS) == ("2026-12-16", "")
    assert w.anchor_of("2026-12-13T20:00:00+08:00", "2026-12-13", DAYS) is None
    assert w.anchor_of("2026-12-20T20:00:00+08:00", "2026-12-20", DAYS) == ("2026-12-17", "")


def test_at_minute():
    pts = [{"time": f"10:{m:02d}", "price": 10 + m} for m in range(0, 40)]
    assert w.at_minute(pts, "10:05") == 15
    assert w.at_minute(pts, "10:05", 30) == 45
    assert w.at_minute(pts, "10:05", 40) is None
    assert w.at_minute(pts, "09:31") == 10


def test_returns_excess_only_for_stocks():
    o = {"target": "600000", "p0": 10, "p30": 10.2, "p_close": None, "p_d1": 9.5, "p_d5": None,
         "b0": 1, "b30": 1.01, "b_close": None, "b_d1": 0.99, "b_d5": None}
    r = w.returns(o)
    assert r["30"] == {"ret": 2.0, "excess": 1.0} and r["d1"] == {"ret": -5.0, "excess": -4.0} and "close" not in r
    assert "excess" not in w.returns({**o, "target": w.MKT})["30"]
