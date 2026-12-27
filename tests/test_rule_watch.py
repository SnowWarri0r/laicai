from services import after_hours as ah
from services import rule_watch as rw
from services.watch_health import coverage_of


def _bars(closes, vol=100.0, opens=None):
    return [{"date": f"d{i:02d}", "open": (opens or closes)[i], "high": c, "low": c, "close": c, "volume": vol} for i, c in enumerate(closes)]


def _by(lights):
    return {x["id"]: x for x in lights}


def test_flat_stock_has_no_light_on():
    assert {x["level"] for x in rw.daily_lights(_bars([10 + (i % 2) * 0.01 for i in range(40)]))} == {"off"}
    assert rw.daily_lights(_bars([10.0] * 20)) == []


def test_runup_heat_and_bias_turn_on():
    L = _by(rw.daily_lights(_bars([10.0] * 25 + [10 * 1.1 ** k for k in range(1, 7)])))
    assert [L[k]["level"] for k in ("heat", "bias", "runup")] == ["on"] * 3 and L["breakma"]["level"] == "off"


def test_break_ma10_needs_volume():
    b = _bars([10.0] * 25 + [10.2, 9.5])
    assert _by(rw.daily_lights(b))["breakma"]["level"] == "near"
    b[-1]["volume"] = 160.0
    assert _by(rw.daily_lights(b))["breakma"]["level"] == "on"


def test_fade_counts_high_open_low_close():
    c = [10.0] * 30
    o = c[:-5] + [10.0, 10.3, 10.3, 10.0, 10.3]
    assert _by(rw.daily_lights(_bars(c, opens=o)))["fade"]["value"] == 3


def test_redline_and_price_lights():
    ab = lambda room, hit=(): {"today": {"room": room, "triggered": list(hit)}}
    assert [rw.redline_light(ab(x))["level"] for x in (0.5, 0.25, 0.1)] == ["off", "near", "on"]
    assert rw.redline_light(ab(-0.01, ["10日偏离"]))["text"] == "已触发" and rw.redline_light(None) is None
    assert [rw.price_light("虚构", p)["level"] for p in (5, 2.5, 1.5)] == ["off", "near", "on"]
    assert rw.price_light("*ST虚构", 8)["level"] == "on"


def _pts(prices, start=571):
    return [{"time": rw.hm(start + i), "price": p, "手": 10} for i, p in enumerate(prices)]


def test_spike_waits_for_next_bar_and_ignores_sealed():
    pts = _pts([10.0] * 10 + [10.1, 10.2, 10.3, 10.4, 10.5] + [10.3] * 5)
    s = rw.spikes(pts, 10.0, 10)
    assert [(x["start"], x["end"], round(x["up"], 3), round(x["back"], 1)) for x in s] == [(580, 585, 0.05, 0.4)]
    assert rw.spikes(pts[:15], 10.0, 10) == []                      # 下一根还没走完
    assert rw.spikes(_pts([10.4] * 10 + [11.0] * 10), 10.0, 10) == []   # 封板不算
    assert round(rw.seg_move(pts, 580, 585), 3) == 0.05


def test_pressed_minutes_need_new_low():
    down = _pts([10.0] + [10 - 0.01 * i for i in range(1, 41)])
    assert rw.pressed(down) == 40
    assert rw.pressed(down + _pts([10.5], 612)) == 0
    assert rw.pressed(_pts([10.0, 9.0, 11.0] + [9.9] * 20)) == 0        # 在线下但没创新低


def test_style_side_keeps_until_clear_flip():
    days = [f"2026-01-{i:02d}" for i in range(1, 27)]
    a = dict(zip(days, [100.0 * 1.01 ** min(i, 20) for i in range(26)]))
    b = dict(zip(days, [100.0] * 26))
    s = rw.style_state("size", "大小盘", ("a", "大盘"), ("b", "小盘"), a, b)
    assert s["lead"] == "大盘" and s["since"] == days[10] and not s["flipped"] and s["diff"] > 0
    b[days[-1]] = 108.0
    s = rw.style_state("size", "大小盘", ("a", "大盘"), ("b", "小盘"), a, b)
    assert s["lead"] == "小盘" and s["flipped"] and s["days"] == 1


def test_shape_stuck_and_ex_right_skipped():
    c = [10.0] * 20
    for _ in range(11):
        c.append(c[-1] * 1.05)
    b = _bars(c)
    b[-2]["high"], b[-4]["high"] = b[-3]["close"] * 1.09, b[-5]["close"] * 1.09
    s = rw.shape(b, 0.10)
    assert s["stuck"] and s["touch"] == 2 and s["streak"] == 0
    b[-6]["open"] = b[-7]["close"] * 0.6
    assert rw.shape(b, 0.10) is None


def test_crowd_and_year_end_and_coverage():
    rows = [{"snap_date": f"2026-{1 + i // 28:02d}-{1 + i % 28:02d}", "board": b, "share_pct": v} for i in range(80)
            for b, v in (("甲", 1 + i * 0.01), ("乙", 3 - i * 0.01), ("丙", 0.1 + i * 0.001))]
    assert [x["board"] for x in rw.crowd_of(rows)["top"]] == ["甲"]
    assert rw.year_end("2026-12-30")["left"] == 1 and rw.year_end("2026-06-01") is None
    r = lambda d, a, z, ok=5: {"date": d, "ok": ok, "first_at": f"{d}T{a}:00", "last_at": f"{d}T{z}:00"}
    got = coverage_of([r("2026-01-06", "09:30", "15:00"), r("2026-01-08", "13:00", "15:00")],
                      ["2026-01-05", "2026-01-06", "2026-01-07", "2026-01-08"], 570, 900)
    assert got == [{"date": "2026-01-06", "share": 1.0}, {"date": "2026-01-07", "share": 0.0}, {"date": "2026-01-08", "share": 0.36}]


def test_after_hours_parse_units():
    f = [""] * 88
    f[1], f[2], f[3], f[30], f[32], f[37], f[58], f[59] = "虚构", "300001", "20.0", "20260105153000", "1.5", "10000", "500", "2500"
    r = ah.parse('v_sz300001="' + "~".join(f) + '";v_x="1~2";')
    assert len(r) == 1 and r[0]["amount"] == 5e6 and r[0]["ratio"] == 0.05


def test_loss_light_needs_both_loss_and_weakness():
    flat = _bars([10.0 + (i % 2) * 0.01 for i in range(40)])
    drop = _bars([10.0 + (i % 2) * 0.01 for i in range(39)] + [9.4])
    assert rw.loss_light(flat, None) is None
    assert rw.loss_light(flat, 9.0)["level"] == "off"
    assert rw.loss_light(drop, 9.0)["level"] == "off"             # 走弱但还在赚
    x = rw.loss_light(drop, 10.0)
    assert x["level"] == "on" and "在 10 日线下" in x["why"] and x["text"] == "-6.0%"
    up = _bars([9.0] * 30 + [9.0 + 0.02 * i for i in range(10)])
    assert rw.loss_light(up, 10.0)["level"] == "near"             # 浮亏但没走弱


class _Plugin:
    display_name = "示例插件"

    def verdicts(self, codes):
        return {c: {"label": "甲", "tone": "muted", "detail": "依据"} for c in codes if c == "600000"}


def test_verdicts_pass_through_and_survive_errors(monkeypatch):
    from services import analyzers as az
    monkeypatch.setattr(az, "get_analyzers", lambda: {"p": _Plugin()})
    assert az.verdicts_all(["600000", "600001"]) == {"600000": {"label": "甲", "tone": "muted", "detail": "依据", "source": "示例插件"}}

    class Bad:
        def verdicts(self, codes):
            raise RuntimeError("x")
    monkeypatch.setattr(az, "get_analyzers", lambda: {"p": Bad(), "q": object()})
    assert az.verdicts_all(["600000"]) == {}


def test_lights_of_carries_notes_only_for_lit_rules(monkeypatch):
    import asyncio
    from services import analyzers as az

    async def costs():
        return {}

    async def row(code, name, scope, day, cost=None):
        return {"code": code, "price": 10, "as_of": "2030-01-02", "lights": [
            rw._light("heat", "近期猛涨", "on", "9%"), rw._light("bias", "离10日线", "off", "1%")]}
    monkeypatch.setattr(rw, "held_costs", costs)
    monkeypatch.setattr(rw, "stock_row", row)
    monkeypatch.setattr(az, "watch_events_all", lambda: {"rule_watch": {"heat": {"short": "统计甲"}, "bias": {"short": "统计乙"}}})
    monkeypatch.setattr(az, "verdicts_all", lambda codes: {})
    r = asyncio.run(rw.lights_of("600000"))
    assert [x.get("历史统计") for x in r["规则灯"]] == ["统计甲", None]
    assert isinstance(r["插件读数"], str)
