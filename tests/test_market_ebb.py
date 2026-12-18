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


def _raw(zt=(), zb=(), dt=(), prev=None, prem=None, ind=None):
    return {"zt": {c: "股" + c for c in zt}, "zb": {c: "股" + c for c in zb}, "dt": {c: "股" + c for c in dt},
            "prev": prev or {}, "prem": prem, "ind": ind or {}}


def test_snapshot_accumulates_crash_and_window(monkeypatch):
    me._days.clear()
    hi = lambda pct: ("高", 3, pct)        # noqa: E731
    seq = iter([
        _raw(dt=[str(i) for i in range(5)], prev={"1": hi(-8.0)}),
        _raw(dt=[str(i) for i in range(8)]),
        _raw(dt=[str(i) for i in range(9)], prev={"2": hi(-9.0), "3": hi(-7.5)}),
        _raw(dt=[str(i) for i in range(30)], prev={"4": hi(-9.9), "1": hi(-8.0)}),
    ])
    monkeypatch.setattr(me, "_fetch_sync", lambda d8: next(seq))
    for t in (600, 605, 610):
        asyncio.run(me.snapshot("2026-12-15", t))
    f = asyncio.run(me.snapshot("2026-12-15", 615))
    assert f["crash_n"] == 4
    ev = {e["kind"]: e for e in me.window_events("2026-12-15", f)}
    assert ev["dt"]["from"] == "10:00" and ev["dt"]["delta"] == 25
    assert ev["crash"]["delta"] == 3 and len(ev["crash"]["names"]) == 3


def test_reseal_repair_ditian_use_earlier_frames(monkeypatch):
    me._days.clear()
    hi = {"a": ("甲", 3, -8.0), "b": ("乙", 2, 1.0), "c": ("丙", 2, 2.0), "d": ("丁", 4, 3.0)}
    seq = iter([
        _raw(zb=["b", "c", "d"], dt=["x"], prev=hi),                          # a 跌超 7%, b c d 炸板, x 跌停
        _raw(zt=["b", "c", "d", "x"], prev={**hi, "a": ("甲", 3, 0.5)}),     # 三只回封, a 翻红, x 地天
    ])
    monkeypatch.setattr(me, "_fetch_sync", lambda d8: next(seq))
    asyncio.run(me.snapshot("2026-12-15", 600))
    f = asyncio.run(me.snapshot("2026-12-15", 605))
    assert f["reseal_n"] == 3 and f["repair_n"] == 1 and f["crash_n"] == 1
    assert f["ditian_new"] == [{"code": "x", "name": "股x"}]
    ev = [e for e in me.window_events("2026-12-15", f) if e["kind"] == "ditian"]
    assert ev and ev[0]["code"] == "x"


def test_drops_and_reseal_deltas():
    ev = {e["kind"]: e for e in me.deltas(_f(600, zt=20, zb=20, dt=30), _f(615, zt=36, zb=8, dt=20) | {"reseal_n": 3, "reseal_new": ["甲"]})}
    assert ev["dt_drop"]["delta"] == 10
    assert ev["zbl_drop"]["prev"] == 50.0 and ev["zbl_drop"]["cur"] == 18.2
    assert ev["reseal"]["names"] == ["甲"]


def test_levels_once_per_day_after_945():
    fired = set()
    fr = _f(580, zt=10, zb=20, dt=60) | {"prem": -2.0}
    assert me.levels(fr, fired) == []
    kinds = [e["kind"] for e in me.levels({**fr, "t": 590}, fired)]
    assert kinds == ["dt_level", "zbl_level", "prem_level"]
    assert me.levels({**fr, "t": 600}, fired) == []


def test_leader_and_rotation():
    assert me.leader_of({"电子": 3, "化工": 3}, "有色") == "有色"      # 打平沿用
    assert me.leader_of({"电子": 2}, None) is None
    assert me.leader_of({"电子": 4, "化工": 3}, None) == "电子"
    seq = ["电子", "电子", "化工", "化工", "电子", "电子", "有色"]
    frames = [{"t": 600 + 5 * i, "leader": x} for i, x in enumerate(seq)]
    r = me.rotation(frames)
    assert r["delta"] == 3 and r["path"] == ["电子", "化工", "电子", "有色"]
    assert me.rotation(frames[:-1]) is None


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
    monkeypatch.setattr(limit_pools, "fill_industry", lambda zt: None)
    r = me._fetch_sync("20261215")
    assert (len(r["zt"]), len(r["zb"]), len(r["dt"])) == (1, 0, 1)
    assert r["prev"]["600002"] == ("丙", 3, -9.9) and r["prem"] is None


def test_finding_text():
    from services import watcher
    f = watcher.market_ebb_finding({"kind": "dt", "prev": 5, "cur": 30, "delta": 25, "from": "10:00", "to": "10:15"}, "2026-12-15")
    assert f["key"] == "market_ebb::2026-12-15::dt::10:00"
    assert "跌停由 5 家增至 30 家" in f["summary"] and "1.2 天" in f["body"]


def test_finding_keys():
    from services import watcher
    lv = watcher.market_ebb_finding({"kind": "dt_level", "cur": 52, "zt": 10, "zb": 5, "to": "10:20"}, "2026-12-15")
    assert lv["key"] == "market_ebb::2026-12-15::dt_level" and "52" in lv["summary"]
    dtb = watcher.market_ebb_finding({"kind": "ditian", "code": "600001", "name": "甲", "to": "13:40"}, "2026-12-15")
    assert dtb["key"].endswith("ditian::600001") and dtb["code"] == "600001" and dtb["name"] == "甲"
    rot = watcher.market_ebb_finding({"kind": "rotation", "delta": 3, "path": ["电子", "化工", "电子", "有色"], "from": "10:00", "to": "10:55"}, "2026-12-15")
    assert "电子 → 化工" in rot["summary"] and rot["key"].endswith("rotation::10:30")
