from services import etf_burst as eb


def _bars(day, amounts):
    return [{"date": f"{day} {hm}:00", "amount": a} for hm, a in amounts.items()]


def test_burst_vs_same_slot_average_and_skips_auction_bars():
    days = [f"2026-01-{d:02d}" for d in range(5, 16)]
    raw = {"510300": [], "510500": []}
    for d in days[:-1]:
        raw["510300"] += _bars(d, {"09:35": 1e8, "10:00": 1e7, "10:05": 1e7, "15:00": 1e7})
        raw["510500"] += _bars(d, {"10:00": 1e7, "10:05": 1e7})
    raw["510300"] += _bars(days[-1], {"09:35": 9e9, "10:00": 1.5e8, "10:05": 2e7, "15:00": 9e9})
    raw["510500"] += _bars(days[-1], {"10:00": 1e7, "10:05": 1e7})
    hits = eb.bursts(eb.slots(raw), days[-1], 7.0)
    assert [h["time"] for h in hits] == ["10:00"] and round(hits[0]["ratio"], 1) == 8.0


def test_needs_enough_base_days():
    raw = {"510300": _bars("2026-01-05", {"10:00": 1e7}) + _bars("2026-01-06", {"10:00": 1e9})}
    assert eb.bursts(eb.slots(raw), "2026-01-06", 8.0) == []


def test_episodes_merge_adjacent_and_lunch_break():
    hits = [{"time": t, "ratio": r} for t, r in (("10:00", 9), ("10:05", 12), ("11:30", 8), ("13:05", 10), ("14:00", 8))]
    eps = eb.episodes(hits)
    assert [(e["start"], e["end"], e["time"], e["bars"]) for e in eps] == [
        ("10:00", "10:05", "10:05", 2), ("11:30", "13:05", "13:05", 2), ("14:00", "14:00", "14:00", 1)]


def _full(day, amounts, o=1.0, c=1.0):
    return [{"date": f"{day} {hm}:00", "amount": a, "open": o, "close": c} for hm, a in amounts.items()]


def test_scan_keeps_indexes_apart_and_merges_same_time():
    days = [f"2026-01-{d:02d}" for d in range(5, 16)]
    base = {"10:00": 1e7, "10:05": 1e7, "13:20": 1e7}
    raw = {c: [b for d in days[:-1] for b in _full(d, base)] for c in ("510050", "510300", "588000")}
    raw["510050"] += _full(days[-1], {**base, "13:20": 1.1e8}, 1.0, 1.002)
    raw["510300"] += _full(days[-1], {**base, "10:05": 9e7, "13:20": 5e7}, 1.0, 0.99)
    raw["588000"] += _full(days[-1], {**base, "10:05": 6e7})
    r = eb.scan(raw, days[-1])
    assert [(g["index"], g["ratio"], g["time"]) for g in r["groups"]] == [("上证50", 11.0, "13:20"), ("沪深300", 9.0, "10:05"), ("科创50", 6.0, "10:05")]
    assert [(e["start"], [p["index"] for p in e["parts"]]) for e in r["episodes"]] == [("10:05", ["沪深300", "科创50"]), ("13:20", ["上证50"])]
    d = [eb.direction(p["chg"]) for e in r["episodes"] for p in e["parts"]]
    assert d == ["下跌", "没动", "拉升"]


def test_auction_share_and_premium():
    days = [f"2026-01-{d:02d}" for d in range(5, 16)]
    bars = [{"date": f"{d} {m}:00", "amount": a} for d in days for m, a in (("10:00", 98.0), ("14:57", 1.0), ("15:00", 1.0 if d != days[-1] else 11.0))]
    r = eb.auction_share(bars, days[-1])
    assert r == {"share": 0.1, "avg": 0.01, "amount": 11.0}
    assert eb.auction_share(bars[:-1], days[-1]) is None
    f = [""] * 88
    f[2], f[3], f[78] = "510300", "4.04", "4.00"
    assert eb.parse_premium('v_sh510300="' + "~".join(f) + '";') == {"510300": 0.01}
