from services import popularity as pop


def _l(codes):
    return [{"code": c, "rank": i + 1, "name": c} for i, c in enumerate(codes)]


def test_merge_weights_and_consensus():
    rows = pop.merge({"ths_day": _l(["A", "B", "C", "D"]), "em": _l(["B", "A", "C", "E"]), "ths_hour": _l(["E", "A", "B", "C"])})
    by = {r["code"]: r for r in rows}
    assert rows[0]["code"] == "A" and rows[0]["score"] == 100.0 and rows[0]["rank"] == 1
    assert by["A"]["ranks"] == {"ths_day": 1, "em": 2, "ths_hour": 2} and by["A"]["n_src"] == 3
    assert by["D"]["n_src"] == 1 and by["D"]["score"] < by["C"]["score"]
    assert [r["rank"] for r in rows] == list(range(1, len(rows) + 1))


def test_merge_renormalizes_when_source_missing():
    rows = pop.merge({"ths_day": [], "em": _l(["X", "Y"]), "ths_hour": []})
    assert [r["code"] for r in rows] == ["X", "Y"] and rows[0]["score"] == 100.0
    assert pop.merge({"ths_day": [], "em": []}) == []


def test_pick_base():
    ts = ["09:30", "09:35", "09:40", "09:45", "09:50", "09:55", "10:00", "10:05"]
    assert pop.pick_base(ts, "10:05") == "09:35"
    assert pop.pick_base(ts[:3], "09:45") == "09:30"          # 不足 20 分钟: 取最早一帧
    assert pop.pick_base(["09:30"], "09:32") is None


def test_attach_change():
    rows = [{"code": c, "rank": i + 1} for i, c in enumerate(["A", "B", "C"])]
    surge = pop.attach_change(rows, {"A": 1, "C": 40}, "09:30")
    by = {r["code"]: r for r in rows}
    assert by["A"]["chg30"] == 0 and by["C"]["chg30"] == 37 and by["B"]["new30"] is True
    assert [r["code"] for r in surge] == ["B", "C"]          # 新进榜(基准帧前 200 之外)排在前
    assert pop.attach_change(rows, {}, None) == []
