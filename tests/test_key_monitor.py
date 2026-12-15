from services import key_monitor as km

DATA = {"current": [{"code": "688489", "name": "甲", "start": "2026-12-07", "end": "2026-12-18", "days_left": 3, "base_close": 50.0}],
        "recent": [{"code": "301391", "name": "乙", "start": "2026-11-30", "end": "2026-12-11", "days_left": 0, "base_close": 68.8}]}


def test_find_and_change():
    assert km.find(DATA, "sh688489")["state"] == "current"
    assert km.find(DATA, "301391")["state"] == "recent"
    assert km.find(DATA, "000001") is None and km.find(None, "000001") is None
    assert km.with_change(km.find(DATA, "688489"), 40.0)["change"] == -0.2
    assert "change" not in km.with_change(km.find(DATA, "301391"), 80.0)
