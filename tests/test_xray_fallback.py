"""ETF 透视在东财 clist 被限流时的兜底源。"""
from services import etf_xray as X


def test_xray_fallbacks_when_clist_empty(monkeypatch):
    X._cache.clear()
    monkeypatch.setattr(X, "_clist", lambda *a, **k: [])
    monkeypatch.setattr(X, "_datacenter_industry_map", lambda: {"688347": ("华虹宏力", "半导体", 3192.0)})
    monkeypatch.setattr(X, "_sina_etf_list", lambda: [{"code": "588810", "name": "科创芯片ETF", "规模亿": 17.6,
                                                       "成交额亿": 1.07, "今日%": 2.8}])
    assert X.industry_map()["688347"][1] == "半导体"
    assert X.etf_universe()[0]["code"] == "588810"
    X._cache.clear()
