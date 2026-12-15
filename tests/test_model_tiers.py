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
    assert L.tier_plan(F.CODEX, {})["fast"] == {"model": "gpt-x", "source": "Codex 默认"}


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
