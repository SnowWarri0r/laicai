from services import entry_review as er
from services import period_review as pr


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


def test_behavior_counts_same_day_and_reentry():
    trades = [_t("2026-01-02", "B"), _t("2026-01-02", "S", sh=100), _t("2026-01-05", "B"),
              _t("2026-01-06", "S"), _t("2026-01-08", "B"), _t("2026-01-09", "S"), _t("2026-01-12", "B")]
    entries = [{"date": "2026-01-05", "pos_day": 0.9, "hold_state": "新建仓", "r5_pct": -2.0, "r20_pct": -5.0},
               {"date": "2026-01-08", "pos_day": 0.1, "hold_state": "低于持仓成本 ≥3% 时加仓", "r5_pct": 1.0, "r20_pct": None}]
    b = pr.behavior("2026-01", trades, entries)
    assert b["same_day"]["n"] == 1 and b["same_day"]["items"][0]["date"] == "2026-01-02"
    assert b["reentry"]["n"] == 3 and b["reentry"]["codes"] == 1      # 01-05 / 01-08 / 01-12 都在清仓之后
    assert b["buy_high"]["n"] == 1 and b["buy_high"]["share"] == 0.5 and b["buy_high"]["mean20_pct"] == -5.0
    assert b["add_below_cost"]["n"] == 1 and b["add_below_cost"]["share"] == 1.0
