from services import entry_review as er


def _t(d, side, px=10.0, sh=100, code="000001", ratio=None):
    return {"code": code, "name": "测试", "market": "A", "date": d, "side": side, "price": px, "shares": sh,
            "fee": 0.0, **({"ratio": ratio} if ratio else {})}


def test_pre_day_states_average_cost_and_sells():
    ev = [_t("2026-01-02", "B", 10, 100), _t("2026-01-05", "B", 8, 100), _t("2026-01-06", "S", 9, 100),
          _t("2026-01-07", "B", 7, 100), _t("2026-01-08", "S", 9, 200), _t("2026-01-09", "B", 9, 100)]
    st = er.pre_day_states(ev)
    assert st["2026-01-02"] == (0.0, None)
    assert st["2026-01-05"] == (100.0, 10.0)
    sh, avg = st["2026-01-07"]                      # 卖出不改平均成本
    assert sh == 100 and abs(avg - 9.0) < 1e-9
    assert st["2026-01-09"][0] == 0                  # 清仓后
    assert er.add_vs_cost(st["2026-01-09"], 9) == er.NEW_POSITION
    assert abs(er.add_vs_cost(st["2026-01-07"], 7) - (7 / 9 - 1)) < 1e-9
    assert er.bucket_of("add_vs_cost", er.add_vs_cost(st["2026-01-07"], 7)) == "低于持仓成本 ≥3% 时加仓"
    assert er.bucket_of("add_vs_cost", er.NEW_POSITION) == "新建仓"


def test_split_adjusts_shares_and_cost():
    ev = [_t("2026-01-02", "B", 10, 100), _t("2026-01-05", "SPLIT", 0, 0, ratio=2), _t("2026-01-06", "B", 5, 100)]
    sh, avg = er.pre_day_states(ev)["2026-01-06"]
    assert sh == 200 and abs(avg - 5.0) < 1e-9


def test_build_cache_follows_trades(monkeypatch):
    import asyncio
    from services import entry_review as er
    decs = [{"code": "600000", "date": "2026-07-01", "shares": 100}]
    calls = []

    async def fake_decisions():
        return list(decs)

    async def fake_build(ck):
        calls.append(len(decs))
        er._cache[ck] = ({"n": len(decs)}, er.time.time())
        return {"n": len(decs)}
    monkeypatch.setattr(er, "_decisions", fake_decisions)
    monkeypatch.setattr(er, "_build", fake_build)
    monkeypatch.setattr(er, "_cache", {})
    assert asyncio.run(er.build())["n"] == 1
    assert asyncio.run(er.build())["n"] == 1 and calls == [1]
    decs.append({"code": "600000", "date": "2026-07-02", "shares": 100})
    assert asyncio.run(er.build())["n"] == 2 and calls == [1, 2]
