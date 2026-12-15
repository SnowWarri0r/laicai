"""调大模型的地方只写逻辑名(smart / balanced / fast), 实际模型由设置里的模型映射决定。
具体模型名只出现在 llm_client(默认映射)与 llm_codex(Codex 换名)里。"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ALLOWED = {"services/llm_client.py", "services/llm_codex.py"}
PAT = re.compile(r"""["']claude-(opus|sonnet|haiku|fable)[a-z0-9.-]*["']""")


def test_call_sites_use_logical_model_names():
    hits = []
    for d in ("services", "api", "scripts"):
        for p in (ROOT / d).rglob("*.py"):
            rel = p.relative_to(ROOT).as_posix()
            if rel in ALLOWED:
                continue
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
                if PAT.search(line.split("#", 1)[0]):
                    hits.append(f"{rel}:{i}: {line.strip()}")
    assert not hits, "写死了具体模型名, 改用 smart / balanced / fast:\n" + "\n".join(hits)


def test_default_aliases_cover_logical_names():
    from services import llm_client
    for alias in ("smart", "balanced", "fast"):
        assert llm_client.resolve_model(alias).startswith("claude-") or llm_client.get_model_map().get(alias)
