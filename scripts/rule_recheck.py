"""规则证据的样本外复核: 只用证据截止日(as_of)之后的新数据重跑回测, 结果追加到 evidence.rechecks。

    python scripts/rule_recheck.py            # 复核个人规则与外部研究两个目录里带 recheck 口径的条目
    python scripts/rule_recheck.py --dry-run  # 只跑不写
    python scripts/rule_recheck.py --rule mine-06

每个规则目录可放 recheck.json: {"cwd": 回测脚本的工作目录, "python": 解释器, "timeout": 秒}; 路径可用 ~。
脚本以环境变量 RECHECK_FROM=as_of 的次日运行, 末行输出 `RECHECK {...}`。原证据字段一律不改。
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from services import rule_library as rl  # noqa: E402


def _cfg(d: Path) -> dict:
    p = d / "recheck.json"
    try:
        c = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        c = {}
    return {"cwd": Path(os.path.expanduser(c.get("cwd") or str(d))),
            "python": os.path.expanduser(c.get("python") or sys.executable),
            "timeout": int(c.get("timeout") or 1800)}


def run_dir(d: Path, only: str = "", dry: bool = False) -> list:
    rp = d / "rules.json"
    if not rp.exists():
        return []
    rules = json.loads(rp.read_text(encoding="utf-8"))
    cfg, today, done = _cfg(d), date.today().isoformat(), []
    for r in rules:
        ev = r.get("evidence") or {}
        rc = ev.get("recheck")
        if not rc or not ev.get("as_of") or (only and r.get("id") != only):
            continue
        start = (date.fromisoformat(ev["as_of"]) + timedelta(days=1)).isoformat()
        env = {**os.environ, "RECHECK_FROM": start}
        try:
            p = subprocess.run([cfg["python"], str(d / rc["script"])], cwd=cfg["cwd"], env=env,
                               capture_output=True, text=True, timeout=cfg["timeout"])
            res = rl.parse_recheck(p.stdout)
            err = None if res else (p.stderr.strip().splitlines() or ["无 RECHECK 输出"])[-1]
        except (OSError, subprocess.TimeoutExpired) as e:
            res, err = None, str(e)
        if res is None:
            print(f"{r['id']}: 复核失败 {err}")
            continue
        rec = rl.apply_recheck(r, res, today)
        done.append((r["id"], rec))
        print(f"{r['id']}: {start} 起 n={rec['n']} {rc.get('label') or rc['metric']}={rec['value']} "
              f"(原证据 {rc['baseline']}) → {rec['verdict']}")
    if done and not dry:
        shutil.copy2(rp, rp.with_name("rules.json.bak-recheck"))
        tmp = rp.with_name("rules.json.tmp")
        tmp.write_text(json.dumps(rules, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, rp)
    return done


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--rule", default="")
    a = ap.parse_args()
    for d in (rl._mine_dir(), rl._ext_dir()):
        run_dir(d, a.rule, a.dry_run)


if __name__ == "__main__":
    main()
