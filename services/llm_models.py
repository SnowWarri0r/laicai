"""按厂商规则给三档(smart / balanced / fast)挑默认模型。

模型名换代很快(例如 DeepSeek 的 deepseek-chat 已下线), 所以优先从接口识别到的模型列表里按规则挑:
同一系列里版本号最新的那款, 再按档位选型号(旗舰 / 均衡 / 轻量)。列表拿不到时才用 PRESETS 里的名字,
页面上标成「预设」, 提示可能过期。
"""
from __future__ import annotations

import re

# 不是对话模型的一律排除
_NON_CHAT = re.compile(r"embed|audio|realtime|tts|whisper|transcri|image|dall-e|moderation|search|rerank|vision|-vl\b|ocr|speech|video|sora|codex-mini", re.I)

# 系列: (识别名字的正则, {档位: 型号正则}); 型号正则按顺序试, 第一个命中的为该档
FAMILIES: dict[str, tuple[str, dict[str, tuple[str, ...]]]] = {
    "claude": (r"claude", {"smart": (r"opus",), "balanced": (r"sonnet",), "fast": (r"sonnet", r"haiku")}),
    "gpt": (r"^(openai/)?gpt-", {"smart": (r"-astra", r"^(openai/)?gpt-[\d.]+$"),
                                 "balanced": (r"-sol", r"-terra", r"^(openai/)?gpt-[\d.]+$"),
                                 "fast": (r"-luna", r"-terra", r"-mini")}),
    "deepseek": (r"deepseek", {"smart": (r"pro", r"reasoner"), "balanced": (r"flash", r"chat"), "fast": (r"flash", r"chat")}),
    "qwen": (r"qwen", {"smart": (r"-max",), "balanced": (r"-plus",), "fast": (r"-flash", r"-turbo")}),
    "gemini": (r"gemini", {"smart": (r"-pro",), "balanced": (r"-flash(?!-lite)",), "fast": (r"-flash",)}),
    "glm": (r"glm", {"smart": (r"^(z-ai/|zhipu/)?glm-[\d.]+$",), "balanced": (r"-air", r"^(z-ai/|zhipu/)?glm-[\d.]+$"),
                     "fast": (r"-flash", r"-air")}),
    "kimi": (r"kimi", {"smart": (r"kimi-k\d",), "balanced": (r"kimi-k\d",), "fast": (r"kimi-k\d", r"latest")}),
    "grok": (r"grok", {"smart": (r"^(x-ai/)?grok-[\d.]+$",), "balanced": (r"fast", r"mini"), "fast": (r"fast", r"mini")}),
}

# 接口地址 → 厂商名与系列优先顺序(中转站认不出时按 RELAY 顺序找第一个有的系列)
HOSTS = (
    ("api.anthropic.com", "Anthropic", ("claude",)),
    ("api.openai.com", "OpenAI", ("gpt",)),
    ("api.deepseek.com", "DeepSeek", ("deepseek",)),
    ("dashscope", "通义千问", ("qwen",)),
    ("bigmodel.cn", "智谱", ("glm",)),
    ("api.z.ai", "智谱", ("glm",)),
    ("moonshot", "Kimi", ("kimi",)),
    ("generativelanguage.googleapis.com", "Gemini", ("gemini",)),
    ("api.x.ai", "xAI", ("grok",)),
    ("openrouter.ai", "OpenRouter", ("claude", "gpt", "gemini", "deepseek", "qwen", "glm", "kimi", "grok")),
)
RELAY = ("claude", "gpt", "gemini", "deepseek", "qwen", "glm", "kimi", "grok")

# 拿不到模型列表时的预设(可能过期, 页面上标「预设」)
PRESETS = {
    "OpenAI": {"smart": "gpt-6-astra", "balanced": "gpt-6-sol", "fast": "gpt-6-luna"},
    "DeepSeek": {"smart": "deepseek-v4-pro", "balanced": "deepseek-v4-flash", "fast": "deepseek-v4-flash"},
    "通义千问": {"smart": "qwen3.7-max", "balanced": "qwen-plus", "fast": "qwen-flash"},
}


def provider_of(base_url: str) -> tuple[str, tuple[str, ...]]:
    host = (base_url or "").lower()
    for key, name, fams in HOSTS:
        if key in host:
            return name, fams
    return "", RELAY


def family_of(model: str) -> str | None:
    for fam, (pat, _t) in FAMILIES.items():
        if re.search(pat, model or "", re.I):
            return fam
    return None


def _version_key(model: str) -> tuple:
    """越新越大: 名字里的版本数字, 其次不带日期快照的别名优先, 再次名字短的优先。"""
    m = (model or "").lower().split("/")[-1]
    dated = bool(re.search(r"20\d{2}-?\d{2}-?\d{2}|-\d{4}$", m))
    core = re.sub(r"20\d{2}-?\d{2}-?\d{2}|-\d{4}$", "", m)
    nums = tuple(int(x) for x in re.findall(r"\d+", core)[:3])
    return (nums, not dated, "preview" not in m, -len(m))


def pick(models: list[str], fam: str, tier: str) -> str | None:
    pat, tiers = FAMILIES[fam]
    pool = [m for m in models if re.search(pat, m, re.I) and not _NON_CHAT.search(m)]
    for sub in tiers[tier]:
        hit = [m for m in pool if re.search(sub, m, re.I)]
        if hit:
            return max(hit, key=_version_key)
    return None


def auto_tiers(models: list[str], base_url: str = "", anchor: str = "") -> tuple[str, dict[str, str]]:
    """识别到的列表 → (系列, {档位: 模型})。anchor = 用户已填的某个模型, 有就只在它的系列里挑。"""
    _name, fams = provider_of(base_url)
    fa = family_of(anchor) if anchor else None
    for fam in ((fa,) if fa else fams):
        got = {t: pick(models, fam, t) for t in ("smart", "balanced", "fast")}
        if got["smart"] or got["balanced"] or got["fast"]:
            first = next(v for v in (got["smart"], got["balanced"], got["fast"]) if v)
            return fam, {t: v or first for t, v in got.items()}
    return "", {}
