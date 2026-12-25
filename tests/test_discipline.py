"""交易纪律核对: 决策合并、移动平均成本重放、各项核对的计数口径。标的与金额均为虚构。"""
import json
from datetime import date

import pytest

from services import discipline as dc


def _t(code, d, side, px, sh, mkt="A", ratio=None):
    return {"code": code, "name": code, "market": mkt, "date": d, "side": side, "price": px,
            "shares": sh, "fee": 0.0, "ratio": ratio}


ALL = lambda d: True  # noqa: E731
CTX = {"entries": {}, "entries_ready": True}


def test_decisions_merge_fills_and_replay_cost():
    ds = dc.decisions([_t("Z1", "2026-01-05", "B", 10.0, 100), _t("Z1", "2026-01-05", "B", 12.0, 100),
                       _t("Z1", "2026-01-08", "B", 9.9, 200), _t("Z1", "2026-01-09", "S", 9.0, 400)])
    b1, b2, s = ds
    assert b1["price"] == 11.0 and not b1["held_before"]
    assert b2["held_before"] and abs(b2["vs_cost"] - (9.9 / 11 - 1)) < 1e-9
    assert abs(b2["cost_after"] - (2200 + 1980)) < 1e-6
    assert s["cleared"] and abs(s["realized"] - (9.0 / 10.45 - 1)) < 1e-9


def test_split_rescales_cost():
    ds = dc.decisions([_t("Z2", "2026-02-01", "B", 100.0, 10, mkt="US"),
                       {**_t("Z2", "2026-02-10", "SPLIT", 0, 0, mkt="US"), "ratio": 4.0},
                       _t("Z2", "2026-02-20", "B", 20.0, 10, mkt="US")])
    assert abs(ds[1]["vs_cost"] - (20 / 25 - 1)) < 1e-9


def test_avg_down_and_rebuy_after_clear():
    ds = dc.decisions([_t("Z3", "2026-03-02", "B", 10.0, 100), _t("Z3", "2026-03-03", "B", 9.5, 100),
                       _t("Z3", "2026-03-04", "S", 9.0, 200), _t("Z3", "2026-03-06", "B", 9.2, 100)])
    app, bad, rows = dc._check("avg_down", {"pct": 3}, ds, CTX, ALL)
    assert len(app) == 1 and len(bad) == 1 and "5.0%" in rows[0]["detail"]
    app, bad, rows = dc._check("rebuy_cleared", {"days": 3}, ds, CTX, ALL)
    assert len(app) == 1 and bad == [("Z3", "2026-03-06")] and "2 天后" in rows[0]["detail"]


def test_pause_after_losses_counts_streak_once():
    tr = []
    for i, c in enumerate(["L1", "L2", "L3"]):
        tr += [_t(c, f"2026-04-0{i + 1}", "B", 10.0, 100), _t(c, f"2026-04-0{i + 2}", "S", 9.0, 100)]
    tr += [_t("N1", "2026-04-05", "B", 5.0, 100), _t("N2", "2026-04-20", "B", 5.0, 100)]
    ds = dc.decisions(tr)
    app, bad, rows = dc._check("pause_after_losses", {"n": 3, "days": 2}, ds, CTX, ALL)
    # 第三次亏损在 04-04, 2 天内的买入只有 04-05 那一笔
    assert len(app) == 1 and len(rows) == 1 and bad == [("N1", "2026-04-05")]


def test_size_after_losses_uses_median_of_prior_buys():
    tr = [_t(f"A{i}", f"2026-05-0{i + 1}", "B", 10.0, 100) for i in range(3)]
    tr += [_t("A0", "2026-05-05", "S", 9.0, 100), _t("A1", "2026-05-06", "S", 9.0, 100),
           _t("BIG", "2026-05-07", "B", 10.0, 300)]
    ds = dc.decisions(tr)
    app, bad, rows = dc._check("size_after_losses", {"n": 2, "k": 2}, ds, CTX, ALL)
    assert bad == [("BIG", "2026-05-07")] and "3.0 倍" in rows[0]["detail"]


def test_entry_based_check_and_window():
    ds = dc.decisions([_t("E1", "2026-06-01", "B", 10.0, 100), _t("E2", "2026-06-10", "B", 10.0, 100)])
    ctx = {"entries": {("E1", "2026-06-01"): {"chg_at_buy_pct": 7.2}, ("E2", "2026-06-10"): {"chg_at_buy_pct": 1.0}},
           "entries_ready": True}
    app, bad, _ = dc._check("chase_up", {"pct": 5}, ds, ctx, ALL)
    assert len(app) == 2 and bad == [("E1", "2026-06-01")]
    app, bad, _ = dc._check("chase_up", {"pct": 5}, ds, ctx, lambda d: d >= "2026-06-05")
    assert len(app) == 1 and bad == []


def test_same_day_round_and_overtrade():
    ds = dc.decisions([_t("R1", "2026-07-01", "B", 10.0, 100), _t("R1", "2026-07-01", "S", 10.5, 100),
                       _t("R2", "2026-07-01", "B", 10.0, 100), _t("R3", "2026-07-01", "B", 10.0, 100)])
    app, bad, _ = dc._check("same_day_round", {}, ds, CTX, ALL)
    assert len(app) == 3 and bad == [("R1", "2026-07-01")]
    _a, bad, rows = dc._check("overtrade", {"n": 2}, ds, CTX, ALL)
    assert len(bad) == 3 and "买入 3 次" in rows[0]["detail"]


def test_overtrade_counts_days(tmp_path, monkeypatch):
    import asyncio
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"rules": [{"id": "o", "title": "t", "enabled": True,
                                        "check": {"type": "overtrade", "params": {"n": 1}}}]}))
    monkeypatch.setenv("LICAI_DISCIPLINE", str(p))

    async def fake_trades():
        return [_t("A", "2026-07-01", "B", 1.0, 100), _t("B", "2026-07-01", "B", 1.0, 100),
                _t("C", "2026-07-02", "B", 1.0, 100)]

    async def fake_ctx(need):
        return dict(CTX)
    monkeypatch.setattr("services.period_review.load_trades", fake_trades)
    monkeypatch.setattr(dc, "_context", fake_ctx)
    r = asyncio.run(dc.report("all"))["rules"][0]
    assert r["n"] == 2 and r["n_bad"] == 1


def test_window():
    today = date(2026, 12, 17)  # 周四
    assert dc.window("week", [], today)[0] == "2026-12-14"
    assert dc.window("month", [], today)[0] == "2026-12-01"
    assert dc.window("day", ["2026-12-15", "2026-12-16"], today)[:2] == ("2026-12-16", "2026-12-16")


def test_rules_file_roundtrip(tmp_path, monkeypatch):
    p = tmp_path / "discipline.json"
    monkeypatch.setenv("LICAI_DISCIPLINE", str(p))
    assert dc.load_rules()["source"] == "default"
    saved = dc.save_rules([{"id": "x1", "title": "t", "enabled": True,
                            "check": {"type": "chase_up", "params": {"pct": "5", "junk": 1}}},
                           {"id": "x2", "title": "m", "enabled": True, "check": None}])
    assert saved["rules"][0]["check"]["params"] == {"pct": 5.0}
    assert json.loads(p.read_text())["rules"][1]["check"] is None
    assert dc.missing_params({"check": {"type": "pause_after_losses", "params": {"n": 3}}}) == ["之后不买入的天数"]
    with pytest.raises(ValueError):
        dc.save_rules([{"id": "x3", "check": {"type": "nope"}}])


def test_report_for_one_code(tmp_path, monkeypatch):
    import asyncio
    p = tmp_path / "d.json"
    p.write_text(json.dumps({"rules": [{"id": "a", "title": "t", "enabled": True,
                                        "check": {"type": "avg_down", "params": {"pct": 3}}}]}))
    monkeypatch.setenv("LICAI_DISCIPLINE", str(p))

    async def fake_trades():
        return [_t("A", "2026-07-01", "B", 10.0, 100), _t("A", "2026-07-03", "B", 9.0, 100),
                _t("B", "2026-07-01", "B", 10.0, 100), _t("B", "2026-07-02", "B", 8.0, 100),
                _t("B", "2026-07-06", "B", 12.0, 100)]

    async def fake_ctx(need):
        return dict(CTX)
    monkeypatch.setattr("services.period_review.load_trades", fake_trades)
    monkeypatch.setattr(dc, "_context", fake_ctx)
    r = asyncio.run(dc.report("all", "B"))["rules"][0]
    assert r["stock"] == {"applied": ["2026-07-02", "2026-07-06"], "violated": ["2026-07-02"]}
    assert [x["code"] for x in r["rows"]] == ["B"]
    assert "stock" not in asyncio.run(dc.report("all"))["rules"][0]


def test_risk_text():
    tab = {"rates": {9: 0.0211, 10: 0.0532}, "base": 0.0119}
    assert dc.risk_text(10, tab) == "风险分在全市场最高的 10%(第 10 档), 历史上这一档 60 日内暴跌 5.3%(全部平均 1.2%)"
    assert dc.risk_text(9, tab).startswith("风险分在全市场 80%~90% 分位(第 9 档)")
    assert dc.risk_text(9, None) == "风险分在全市场 80%~90% 分位(第 9 档)"
