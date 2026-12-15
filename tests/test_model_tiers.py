import pytest

from services import llm_client as L
from services import llm_formats as F


def test_tier_plan_by_format_and_borrowing(monkeypatch):
    p = L.tier_plan(F.ANTHROPIC, {})
    assert p["smart"] == {"model": "claude-opus-5-5", "source": "默认"}
    p = L.tier_plan(F.OPENAI_CHAT, {"smart": "deepseek-chat"})
    assert p["fast"] == {"model": "deepseek-chat", "source": "沿用 smart 档"}
    assert p["balanced"]["source"] == "沿用 smart 档"
    p = L.tier_plan(F.OPENAI_CHAT, {"smart": "big", "fast": "small"})
    assert p["balanced"]["model"] == "big" and p["fast"]["model"] == "small"
    assert all(x["model"] is None for x in L.tier_plan(F.OPENAI_RESPONSES, {}).values())
    from services import llm_codex
    monkeypatch.setattr(llm_codex, "default_model", lambda: "gpt-x")
    monkeypatch.setattr(llm_codex, "models", lambda: [])
    assert L.tier_plan(F.CODEX, {})["fast"] == {"model": "gpt-x", "source": "Codex 默认"}
    monkeypatch.setattr(llm_codex, "models", lambda: ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-luna"])
    p = L.tier_plan(F.CODEX, {})
    assert [p[t]["model"] for t in L.TIERS] == ["gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-luna"]
    assert p["smart"]["source"] == "自动(Codex, 已识别)"


def test_resolve_raises_when_openai_unconfigured(monkeypatch):
    monkeypatch.setattr(L, "_api_format", F.OPENAI_CHAT)
    monkeypatch.setattr(L, "_model_map", {})
    with pytest.raises(L.ModelNotConfigured):
        L.resolve_model("smart")
    assert L.resolve_model("some-full-name") == "some-full-name"
    monkeypatch.setattr(L, "_model_map", {"balanced": "m1"})
    assert L.resolve_model("smart") == "m1"


def test_anthropic_keeps_defaults_for_unset_tiers():
    p = L.tier_plan(F.ANTHROPIC, {"smart": "claude-x"})
    assert p["smart"]["model"] == "claude-x" and p["balanced"] == {"model": "claude-sonnet-5-5", "source": "默认"}


def test_provider_detection_presets_and_anchor(monkeypatch):
    monkeypatch.setattr(L, "_detected", {"key": "", "models": []})
    ds = "https://api.deepseek.com"
    p = L.tier_plan(F.OPENAI_CHAT, {}, ds)
    assert p["smart"]["model"] == "deepseek-v4-pro" and p["smart"]["source"].startswith("预设(DeepSeek")
    L.set_detected(["deepseek-v4-pro", "deepseek-v4-flash", "deepseek-v5-pro", "deepseek-v5-flash"], F.OPENAI_CHAT, ds)
    p = L.tier_plan(F.OPENAI_CHAT, {}, ds)
    assert p["smart"] == {"model": "deepseek-v5-pro", "source": "自动(DeepSeek, 已识别)"} and p["fast"]["model"] == "deepseek-v5-flash"
    # 识别列表绑定在 格式|地址 上, 换了地址不再用
    assert L.tier_plan(F.OPENAI_CHAT, {}, "https://other.example/v1")["smart"]["model"] is None
    # 中转站: 跟着已填那档的系列挑
    relay = "https://relay.example/v1"
    L.set_detected(["claude-opus-5-5", "claude-sonnet-5-5", "qwen3.7-max", "qwen3.7-plus", "qwen3.6-flash"], F.OPENAI_CHAT, relay)
    p = L.tier_plan(F.OPENAI_CHAT, {"smart": "qwen3.7-max"}, relay)
    assert p["balanced"]["model"] == "qwen3.7-plus" and p["fast"]["model"] == "qwen3.6-flash"
    p = L.tier_plan(F.OPENAI_CHAT, {}, relay)
    assert p["smart"]["model"] == "claude-opus-5-5" and p["smart"]["source"] == "自动(claude 系列, 已识别)"
    # 填了一档但识别不到同系列时, 不用预设, 沿用已填的档
    p = L.tier_plan(F.OPENAI_CHAT, {"smart": "my-own"}, ds)
    assert p["fast"] == {"model": "my-own", "source": "沿用 smart 档"}
