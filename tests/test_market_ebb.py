import asyncio

import pandas as pd

from services import market_ebb as me


def _f(t, zt=40, zb=10, dt=5, crash_n=0, crash_new=None):
    return {"t": t, "zt": zt, "zb": zb, "dt": dt, "crash_n": crash_n, "crash_new": crash_new or []}


def test_deltas_thresholds():
    assert me.deltas(_f(600), _f(615, dt=19)) == []
    ev = me.deltas(_f(600), _f(615, dt=20, zt=30, zb=25, crash_n=3, crash_new=["甲"]))
    kinds = {e["kind"]: e for e in ev}
    assert kinds["dt"]["delta"] == 15
    assert kinds["zbl"]["prev"] == 20.0 and kinds["zbl"]["cur"] == 45.5
    assert kinds["crash"]["names"] == ["甲"]


def test_zbl_needs_enough_limit_ups():
    assert me.zbl({"zt": 5, "zb": 9}) is None
    assert me.deltas(_f(600, zt=10, zb=0), _f(615, zt=5, zb=9)) == []


def test_base_frame_same_session_and_lag():
    frames = [_f(675), _f(680), _f(690)]
    assert me.base_frame(frames, 785) is None            # 13:05 不和上午比
    assert me.base_frame(frames, 690)["t"] == 675
    assert me.base_frame(frames, 689) is None


def test_keep_filters_st_bj_new():
    assert me._keep("600000", "浦发银行")
    assert not me._keep("600001", "*ST某某") and not me._keep("830001", "某北交") and not me._keep("920001", "某")
    assert not me._keep("301001", "N新股") and not me._keep("688001", "C次新")


def test_snapshot_accumulates_crash_and_window(monkeypatch):
    me._frames.clear(); me._crashed.clear()
    seq = iter([
        {"zt": 40, "zb": 10, "dt": 5, "crash": {"1": "甲"}},
        {"zt": 40, "zb": 10, "dt": 8, "crash": {}},
        {"zt": 40, "zb": 10, "dt": 9, "crash": {"2": "乙", "3": "丙"}},
        {"zt": 40, "zb": 10, "dt": 30, "crash": {"4": "丁", "1": "甲"}},
    ])
    monkeypatch.setattr(me, "_fetch_sync", lambda d8: next(seq))
    for t in (600, 605, 610):
        asyncio.run(me.snapshot("2026-12-15", t))
    f = asyncio.run(me.snapshot("2026-12-15", 615))
    assert f["crash_n"] == 4
    ev = {e["kind"]: e for e in me.window_events("2026-12-15", f)}
    assert ev["dt"]["from"] == "10:00" and ev["dt"]["delta"] == 25
    assert ev["crash"]["delta"] == 3 and sorted(ev["crash"]["names"]) == ["丁", "丙", "乙"]


def test_fetch_counts_and_crash(monkeypatch):
    import akshare as ak
    from services import limit_pools
    monkeypatch.setattr(limit_pools, "_key", lambda: None)   # 只测东财兜底这条路
    zt = pd.DataFrame({"代码": ["600000", "600001"], "名称": ["甲", "ST乙"]})
    prev = pd.DataFrame({"代码": ["600002", "600003", "600004"], "名称": ["丙", "丁", "戊"],
                         "昨日连板数": [3, 1, 2], "涨跌幅": [-9.9, -10.0, -3.0]})
    monkeypatch.setattr(ak, "stock_zt_pool_em", lambda date: zt)
    monkeypatch.setattr(ak, "stock_zt_pool_zbgc_em", lambda date: (_ for _ in ()).throw(ValueError()))
    monkeypatch.setattr(ak, "stock_zt_pool_dtgc_em", lambda date: zt)
    monkeypatch.setattr(ak, "stock_zt_pool_previous_em", lambda date: prev)
    r = me._fetch_sync("20261215")
    assert (r["zt"], r["zb"], r["dt"]) == (1, 0, 1)
    assert list(r["crash"]) == ["600002"]


def test_finding_text():
    from services import watcher
    f = watcher.market_ebb_finding({"kind": "dt", "prev": 5, "cur": 30, "delta": 25, "from": "10:00", "to": "10:15"}, "2026-12-15")
    assert f["key"] == "market_ebb::2026-12-15::dt::10:00"
    assert "跌停由 5 家增至 30 家" in f["summary"] and "1.2 天" in f["body"]
