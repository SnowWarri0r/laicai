from services import llm_models as M

OPENAI = ["gpt-6-astra", "gpt-6.3-astra", "gpt-6.2-sol", "gpt-6.1-terra", "gpt-6-luna", "gpt-6.1-luna",
          "text-embedding-3-large", "gpt-6.1-luna-realtime", "gpt-6-astra-2026-05-01"]
DEEPSEEK = ["deepseek-v4-pro", "deepseek-v4-flash", "deepseek-chat", "deepseek-reasoner"]
QWEN = ["qwen3.7-max", "qwen3.6-max", "qwen-plus", "qwen3.7-plus", "qwen3.6-flash", "qwen-flash", "qwen-vl-max", "text-embedding-v4"]
RELAY = ["claude-opus-5-5", "claude-opus-5", "claude-sonnet-5-5", "claude-haiku-5", "gpt-6.3-astra", "deepseek-v4-pro"]


def test_openai_tiers_pick_latest_of_each_line():
    fam, t = M.auto_tiers(OPENAI, "https://api.openai.com/v1")
    assert fam == "gpt" and t == {"smart": "gpt-6.3-astra", "balanced": "gpt-6.2-sol", "fast": "gpt-6.1-luna"}


def test_deepseek_and_qwen():
    assert M.auto_tiers(DEEPSEEK, "https://api.deepseek.com")[1] == {
        "smart": "deepseek-v4-pro", "balanced": "deepseek-v4-flash", "fast": "deepseek-v4-flash"}
    assert M.auto_tiers(QWEN, "https://dashscope.aliyuncs.com/compatible-mode/v1")[1] == {
        "smart": "qwen3.7-max", "balanced": "qwen3.7-plus", "fast": "qwen3.6-flash"}


def test_relay_prefers_claude_and_follows_anchor_family():
    assert M.auto_tiers(RELAY, "https://relay.example/v1")[1] == {
        "smart": "claude-opus-5-5", "balanced": "claude-sonnet-5-5", "fast": "claude-sonnet-5-5"}
    fam, t = M.auto_tiers(RELAY, "https://relay.example/v1", anchor="deepseek-v4-pro")
    assert fam == "deepseek" and t["fast"] == "deepseek-v4-pro"       # 系列里只有一款, 三档都用它


def test_openrouter_prefixed_ids():
    ids = ["anthropic/claude-opus-5.5", "anthropic/claude-sonnet-5.5", "openai/gpt-6-astra"]
    assert M.auto_tiers(ids, "https://openrouter.ai/api/v1")[1]["smart"] == "anthropic/claude-opus-5.5"


def test_unknown_list_gives_nothing():
    assert M.auto_tiers(["mystery-model"], "https://x.example/v1") == ("", {})
