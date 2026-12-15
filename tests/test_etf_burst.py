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
    hits = eb.bursts(eb.slots(raw), days[-1])
    assert [h["time"] for h in hits] == ["10:00"] and round(hits[0]["ratio"], 1) == 8.0


def test_needs_enough_base_days():
    raw = {"510300": _bars("2026-01-05", {"10:00": 1e7}) + _bars("2026-01-06", {"10:00": 1e9})}
    assert eb.bursts(eb.slots(raw), "2026-01-06") == []


def test_episodes_merge_adjacent_and_lunch_break():
    hits = [{"time": t, "ratio": r} for t, r in (("10:00", 9), ("10:05", 12), ("11:30", 8), ("13:05", 10), ("14:00", 8))]
    eps = eb.episodes(hits)
    assert [(e["start"], e["end"], e["time"], e["bars"]) for e in eps] == [
        ("10:00", "10:05", "10:05", 2), ("11:30", "13:05", "13:05", 2), ("14:00", "14:00", "14:00", 1)]
