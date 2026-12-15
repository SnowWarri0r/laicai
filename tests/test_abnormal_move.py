from services import abnormal_move as am


def _days(n):
    return [f"2026-01-{i + 1:02d}" if i < 31 else f"2026-02-{i - 30:02d}" for i in range(n)]


def test_board_and_index_mapping():
    assert am.board_of("600410") == "sh_main" and am.board_of("002268") == "sz_main"
    assert am.board_of("301316") == "gem" and am.board_of("688175") == "star" and am.board_of("920045") == "bj"
    assert am.board_of("588170") is None and am.board_of("abc") is None


def test_flat_market_gives_full_space():
    d = _days(40)
    r = am.compute("sz_main", [(x, 10.0) for x in d], {x: 1000.0 for x in d})
    assert r["severe"]["d10"] == 0 and r["severe"]["space10"] == 1.0
    assert r["next_day"]["cap"] == 20.0 and r["next_day"]["binding"] == "10日偏离"
    assert r["next_day"]["limit_up"] == 11.0 and not r["next_day"]["limit_up_crosses"]
    assert r["ordinary"]["triggers"] == []


def test_doubling_in_ten_days_hits_red_line_and_ordinary_resets():
    d = _days(40)
    px = [10.0] * 30 + [10.0 * 1.0718 ** k for k in range(1, 11)]   # 最后 10 天约翻倍
    r = am.compute("sz_main", list(zip(d, px)), {x: 1000.0 for x in d})
    assert r["severe"]["d10"] >= 0.99
    assert r["next_day"]["limit_up_crosses"]
    trig = r["ordinary"]["triggers"]
    # 每日 +7.18%, 3 日累计 21.5% 触发一次, 次日起重新累计 -> 10 天内 3 次
    assert [t["dir"] for t in trig] == ["up"] * 3 and r["ordinary"]["recent_up"] == 3
    # 主板上限 4 次, 已 3 次: 再触发一次即凑满, 普通异动上沿进入约束
    assert r["next_day"]["cap_ordinary"] is not None


def test_index_rise_offsets_deviation():
    d = _days(40)
    px = [10.0] * 30 + [10.0 * 1.0718 ** k for k in range(1, 11)]
    idx = [1000.0] * 30 + [1000.0 * 1.0718 ** k for k in range(1, 11)]
    r = am.compute("sz_main", list(zip(d, px)), dict(zip(d, idx)))
    assert abs(r["severe"]["d10"]) < 1e-6 and r["ordinary"]["triggers"] == []


def test_short_history_returns_none():
    d = _days(20)
    assert am.compute("sh_main", [(x, 10.0) for x in d], {x: 1.0 for x in d}) is None


def test_today_red_line_room_and_trigger():
    d = _days(40)
    r = am.compute("sz_main", [(x, 10.0) for x in d], {x: 1000.0 for x in d})
    assert r["today"] == {"cap": 20.0, "room": 1.0, "binding": "10日偏离", "triggered": []}
    px = [10.0] * 30 + [10.0 * 1.0718 ** k for k in range(1, 11)]
    r = am.compute("sz_main", list(zip(d, px)), {x: 1000.0 for x in d})
    assert "10日偏离" in r["today"]["triggered"] and r["today"]["room"] <= 0


def test_patch_today_only_when_prev_close_matches():
    c = [("2026-01-01", 10.0)]
    assert am._patch_today(c, "2026-01-02", {"prev_close": 10.01, "price": 10.5, "volume_hand": 5})[-1] == ("2026-01-02", 10.5)
    assert am._patch_today(c, "2026-01-02", {"prev_close": 9.0, "price": 10.5, "volume_hand": 5}) == c      # 除权
    assert am._patch_today(c, "2026-01-02", {"prev_close": 10.0, "price": 10.0, "volume_hand": 0}) == c    # 停牌
    assert am._patch_today(c, "2026-01-01", {"prev_close": 10.0, "price": 11.0, "volume_hand": 5}) == c    # 已有当天
