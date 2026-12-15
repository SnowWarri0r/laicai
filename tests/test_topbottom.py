from services import topbottom as tb


def _bars(closes):
    return [{"high": c * 1.01, "low": c * 0.99, "close": c} for c in closes]


def test_sma_matches_tdx_recursion():
    assert tb._sma([10, 20, 30], 2, 1) == [10, 15.0, 22.5]
    assert tb._sma([None, 4, 8], 2, 1) == [None, 4, 6.0]


def test_rising_prices_read_high_and_falling_read_low():
    up = tb.line(_bars([10 + i * 0.1 for i in range(300)]))
    down = tb.line(_bars([40 - i * 0.1 for i in range(300)]))
    assert up[-1] < tb.HIGH_LINE and tb.level_of(up[-1]) == "高位"
    assert down[-1] > tb.LOW_LINE and tb.level_of(down[-1]) == "低位"
    assert tb.line([{"high": 1, "low": 1, "close": 1}] * 3) == [None] * 3


def test_level_and_combine():
    assert tb.level_of(80) == "低位" and tb.level_of(20) == "高位" and tb.level_of(50) == "中位" and tb.level_of(None) is None
    assert tb.combine("低位", "低位") == "低位" and tb.combine("低位", "中位") == "中位"
    assert tb.combine("中位", "高位") == "高位" and tb.combine(None, "低位") is None


def test_patch_day_fills_missing_today_only():
    bars = [{"date": "2026-01-01 15:00", "high": 10.2, "low": 9.8, "close": 10.0}]
    q = {"price": 10.5, "high": 10.6, "low": 9.9, "prev_close": 10.0, "volume_hand": 9}
    assert tb.patch_day(bars, "2026-01-02", q)[-1] == {"date": "2026-01-02 15:00", "high": 10.6, "low": 9.9, "close": 10.5}
    assert tb.patch_day(bars, "2026-01-01", q) == bars
    assert tb.patch_day(bars, "2026-01-02", {**q, "prev_close": 9.0}) == bars
    assert tb.patch_day(bars, "2026-01-02", {**q, "volume_hand": 0}) == bars
