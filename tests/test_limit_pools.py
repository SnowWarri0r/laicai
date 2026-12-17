from services import limit_pools as L


def test_lb_only_counts_consecutive():
    assert L._lb("2连板", 2) == 2
    assert L._lb("首板", 1) == 1
    assert L._lb("5天4板", 4) == 1
    assert L._lb("", 3) == 3
    assert L._lb(None, None) == 1


def test_is_st():
    assert L._is_st("*ST东珠")
    assert L._is_st("某某", True)
    assert not L._is_st("兆威机电", False)


def _patch(monkeypatch, ths: dict, em: dict, key="k"):
    monkeypatch.setattr(L, "_key", lambda: key)
    monkeypatch.setattr(L, "_session", lambda: object())
    monkeypatch.setattr(L, "_THS", ths)
    monkeypatch.setattr(L, "_EM", em)


def _boom(*_):
    raise L._ThsError("x")


def test_ths_first_em_fallback_per_pool(monkeypatch):
    rows = [{"code": "1"}]
    _patch(monkeypatch,
           {"zt": lambda s, d: rows, "zb": _boom, "dt": lambda s, d: [], "prev": lambda s, d: rows},
           {"zt": lambda d: None, "zb": lambda d: rows, "dt": lambda d: rows, "prev": lambda d: rows})
    p = L.fetch("20200102")
    assert p["source"] == {"zt": "ths", "zb": "em", "dt": "ths", "prev": "em"}   # 过去的日子 prev 走东财
    assert p["dt"] == []


def test_no_key_uses_em(monkeypatch):
    _patch(monkeypatch, {k: _boom for k in ("zt", "zb", "dt", "prev")},
           {k: (lambda d: None) for k in ("zt", "zb", "dt", "prev")}, key=None)
    p = L.fetch("20200102", pools=("zt",))
    assert p["zt"] is None and p["source"] == {"zt": None}
