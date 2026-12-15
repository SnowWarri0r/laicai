"""本地交易规则库: 可选接入, 供问答按情境检索规则与原文。

规则库是一个目录, 只放在本机(默认 ~/data/rule-library, 环境变量 LICAI_RULE_LIBRARY 可改), 不进仓库。
目录里三样东西都可选, 有哪样用哪样:

    rules.json     规则列表, 每条 {id, system, kind, title, text, when?, indicators?, params?, confidence?, tags?}
                   system = 所属打法体系(aggressive 打板 / band 波段 / dip 低吸 / review 复盘 / common 通用)
    themes.json    主题卡片 {"taxonomy": [...], "cards": [{category, title, content, is_hard_rule?,
                   hypothesis?, falsify_cond?, evolution_2023_2026?, dates?, tags?}]}
    notes.sqlite   原文: 表 kb_note(doc_id, date, year, title, body) + FTS5 虚表 kb_note_fts(trigram, 按段落)

都没有时各函数返回空, 调用方照旧工作。

另有一个可选的个人规则目录(默认 ~/data/rule-library-mine, 环境变量 LICAI_RULE_LIBRARY_MINE 可改), 放使用者
自己总结的打法, 与上面的规则库分开存放(重新同步规则库时不会覆盖)。其中 rules.json 格式同上, system 缺省为
mine(我的规则); 可多带 evidence 字段, 记录这条规则在历史数据上的验证结果。检索时个人规则略加分。

外部研究目录(默认 ~/data/rule-library-ext, 环境变量 LICAI_RULE_LIBRARY_EXT 可改)放第三方的实证统计、研究文章拆出的
规则, 格式同上, system 缺省为 ext(外部研究); 可带 source(出处与样本口径)与 evidence(本机复核结果)。不加分。

evidence 记下得出结论时的事实链, 之后只用截止日以后的新数据复核(样本外), 不拿新数据回头改写原证据:

    summary      结论与关键数字
    as_of        证据所用数据的截止日;  window  样本区间;  falsify_if  什么结果算被推翻(给人看的一句话)
    recheck      可选, 复核口径 {script, metric, label, baseline, min_n?, band?}: script 相对规则目录, 只统计
                 事件日晚于 as_of 的样本, 末行输出 `RECHECK {"n":…, metric:…, "win":…}`; baseline 为原证据的该指标
    rechecks     复核记录, 由 scripts/rule_recheck.py 追加 {date, from, n, value, win, verdict}

复核结论只比较方向: 与原证据同号为「一致」, 落进 ±band(默认 0.5%) 为「变弱」, 异号为「反向」,
原证据本身在 ±band 内而新数据走出方向为「偏离」, 样本数不到 min_n(默认 30) 为「样本不足」。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
from datetime import date
from pathlib import Path

SYSTEMS = {"aggressive": "打板", "band": "波段", "dip": "低吸", "review": "复盘", "common": "通用", "theme": "主题卡片",
           "mine": "我的规则", "ext": "外部研究"}
_cache: dict = {"key": None, "rules": []}


def _dir() -> Path:
    return Path(os.environ.get("LICAI_RULE_LIBRARY") or Path.home() / "data" / "rule-library").expanduser()


def _mine_dir() -> Path:
    return Path(os.environ.get("LICAI_RULE_LIBRARY_MINE") or Path.home() / "data" / "rule-library-mine").expanduser()


def _ext_dir() -> Path:
    return Path(os.environ.get("LICAI_RULE_LIBRARY_EXT") or Path.home() / "data" / "rule-library-ext").expanduser()


def _mtime(p: Path) -> float:
    try:
        return p.stat().st_mtime
    except OSError:
        return 0.0


def _load() -> list:
    d = _dir()
    rp, tp, mp, ep = d / "rules.json", d / "themes.json", _mine_dir() / "rules.json", _ext_dir() / "rules.json"
    key = (str(d), _mtime(rp), _mtime(tp), str(mp), _mtime(mp), str(ep), _mtime(ep))
    if _cache["key"] == key:
        return _cache["rules"]
    out = []
    if key[1]:
        try:
            for r in json.loads(rp.read_text(encoding="utf-8")):
                if r.get("title") and r.get("text"):
                    out.append({**r, "system": r.get("system") or "common"})
        except (OSError, ValueError):
            pass
    if key[2]:
        try:
            for i, c in enumerate(json.loads(tp.read_text(encoding="utf-8")).get("cards") or []):
                if c.get("title") and c.get("content"):
                    out.append({"id": f"card-{i}", "system": "theme", "kind": c.get("category", ""),
                                "title": c["title"], "text": c["content"], "tags": c.get("tags") or [],
                                "hard": bool(c.get("is_hard_rule")), "premise": c.get("hypothesis", ""),
                                "invalid_when": c.get("falsify_cond", ""),
                                "recent_change": c.get("evolution_2023_2026", ""), "dates": c.get("dates") or []})
        except (OSError, ValueError, AttributeError):
            pass
    if key[4]:
        try:
            for r in json.loads(mp.read_text(encoding="utf-8")):
                if r.get("title") and r.get("text"):
                    out.append({**r, "system": r.get("system") or "mine", "mine": True})
        except (OSError, ValueError):
            pass
    if key[6]:
        try:
            for r in json.loads(ep.read_text(encoding="utf-8")):
                if r.get("title") and r.get("text"):
                    out.append({**r, "system": r.get("system") or "ext", "ext": True})
        except (OSError, ValueError):
            pass
    _cache.update(key=key, rules=out)
    return out


def rules() -> list:
    return _load()


BAND, MIN_N, REVIEW_DAYS = 0.005, 30, 45


def verdict(baseline: float, value, n: int, min_n: int = MIN_N, band: float = BAND) -> str:
    """样本外复核结论: 只比较新数据上的指标与原证据的方向。"""
    if value is None or n < min_n:
        return "样本不足"
    sign = lambda x: 0 if abs(x) < band else (1 if x > 0 else -1)
    b, v = sign(baseline), sign(value)
    if b == v:
        return "一致"
    if b == 0:
        return "偏离"
    return "变弱" if v == 0 else "反向"


def evidence_view(ev: dict, today: date | None = None) -> dict:
    """给问答看的证据: 原结论 + 截止日 + 最近一次样本外复核, 不带复核口径与完整历史。"""
    if not isinstance(ev, dict):
        return ev
    today = today or date.today()
    out = {k: ev[k] for k in ("summary", "n", "as_of", "window", "falsify_if", "data") if ev.get(k) not in (None, "")}
    rc, hist = ev.get("recheck"), ev.get("rechecks") or []
    if not ev.get("as_of"):
        return out
    last = hist[-1] if hist else None
    if last:
        out["oos_recheck"] = {k: last.get(k) for k in ("date", "from", "n", "value", "win", "verdict")}
        if rc:
            out["oos_recheck"]["metric"] = rc.get("label") or rc.get("metric")
            out["oos_recheck"]["baseline"] = rc.get("baseline")
    try:
        age = (today - date.fromisoformat(ev["as_of"])).days
    except ValueError:
        age = None
    if age is not None:
        out["age_days"] = age
    if not rc:
        out["oos_status"] = "无复核脚本"
    elif not last:
        out["oos_status"] = "未复核"
    else:
        out["oos_status"] = last.get("verdict")
        try:
            if (today - date.fromisoformat(last["date"])).days > REVIEW_DAYS:
                out["recheck_due"] = True
        except (KeyError, ValueError):
            pass
    return out


def apply_recheck(rule: dict, result: dict, today: str, keep: int = 24) -> dict | None:
    """把一次复核脚本的输出记到 rule.evidence.rechecks 末尾, 返回这条记录。原证据字段不动。"""
    ev = rule.get("evidence") or {}
    rc = ev.get("recheck")
    if not rc or not ev.get("as_of"):
        return None
    n = int(result.get("n") or 0)
    value = result.get(rc["metric"])
    rec = {"date": today, "from": ev["as_of"], "n": n,
           "value": None if value is None else round(float(value), 4),
           "win": None if result.get("win") is None else round(float(result["win"]), 4),
           "verdict": verdict(float(rc["baseline"]), value, n, int(rc.get("min_n", MIN_N)), float(rc.get("band", BAND)))}
    ev["rechecks"] = (ev.get("rechecks") or [])[-(keep - 1):] + [rec]
    rule["evidence"] = ev
    return rec


def parse_recheck(stdout: str) -> dict | None:
    for line in reversed((stdout or "").splitlines()):
        if line.startswith("RECHECK "):
            try:
                return json.loads(line[8:])
            except ValueError:
                return None
    return None


def _notes_db() -> Path | None:
    p = _dir() / "notes.sqlite"
    return p if p.exists() else None


def available() -> bool:
    return bool(rules()) or _notes_db() is not None


def stats() -> dict:
    by: dict = {}
    for r in rules():
        k = "mine" if r.get("mine") else "ext" if r.get("ext") else r["system"]
        by[k] = by.get(k, 0) + 1
    n = 0
    db = _notes_db()
    if db:
        try:
            with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
                n = c.execute("select count(*) from kb_note").fetchone()[0]
        except sqlite3.Error:
            n = 0
    return {"rules": by, "notes": n}


def _grams(s: str) -> set:
    s = "".join(ch for ch in s if "一" <= ch <= "鿿" or ch.isalnum())
    return {s[i:i + 2] for i in range(len(s) - 1)} | set(s)


def _resolve_system(system: str) -> str:
    s = (system or "").strip()
    if not s:
        return ""
    for k, v in SYSTEMS.items():
        if s in (k, v):
            return k
    return s


def search(query: str, system: str = "", limit: int = 8) -> list:
    """按关键词找规则: 标题命中权重最高, 其次标签与正文; 可信度高、硬规则略加分。"""
    q = _grams(query or "")
    if not q:
        return []
    sys_key = _resolve_system(system)
    scored = []
    for r in rules():
        if sys_key and r["system"] != sys_key and not (sys_key in ("mine", "ext") and r.get(sys_key)):
            continue
        s = (3 * len(q & _grams(r["title"])) + 2 * len(q & _grams(" ".join(r.get("tags") or [])))
             + len(q & _grams(r["text"])))
        if s:
            bonus = (2 if r.get("confidence") == "high" else 0) + (2 if r.get("hard") else 0) + (3 if r.get("mine") else 0)
            scored.append((s + bonus, r))
    scored.sort(key=lambda x: -x[0])
    out = []
    for _, r in scored[:limit]:
        label = SYSTEMS.get(r["system"], r["system"])
        for layer in ("mine", "ext"):
            if r.get(layer) and r["system"] != layer:
                label = f"{SYSTEMS[layer]}·{label}"
        item = {"id": r["id"], "system": label, "kind": r.get("kind", ""),
                "title": r["title"], "text": r["text"]}
        for layer in ("mine", "ext"):
            if r.get(layer):
                item[layer] = True
        for k in ("when", "indicators", "params", "confidence", "tags", "hard", "premise", "invalid_when",
                  "recent_change", "dates", "evidence", "source"):
            if r.get(k):
                item[k] = evidence_view(r[k]) if k == "evidence" else r[k]
        out.append(item)
    return out


def _fts_query(q: str) -> str:
    # trigram 分词: 每个词至少 3 个字才进索引; 短词留给 LIKE 兜底
    terms = [t for t in re.split(r"\s+", q.strip()) if t]
    return " AND ".join('"' + t.replace('"', '""') + '"' for t in terms if len(t) >= 3)


def search_notes(query: str, since: str = "", until: str = "", limit: int = 8) -> list:
    """在原文里全文检索, 返回命中段落的上下文(按日期新到旧)。空格分隔的多个词须同时出现在一段里。"""
    db = _notes_db()
    q = (query or "").strip()
    if not db or not q:
        return []
    where, args = [], []
    if since:
        where.append("date >= ?")
        args.append(since)
    if until:
        where.append("date <= ?")
        args.append(until)
    extra = (" AND " + " AND ".join(where)) if where else ""
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            fq = _fts_query(q)
            short = [t for t in re.split(r"\s+", q) if t and len(t) < 3]
            if fq:
                sql = (f"SELECT doc_id, date, title, snippet(kb_note_fts, 5, '【', '】', '…', 48) FROM kb_note_fts "
                       f"WHERE kb_note_fts MATCH ?{extra}" + "".join(" AND text LIKE ?" for _ in short)
                       + " ORDER BY date DESC LIMIT ?")
                rows = c.execute(sql, [fq, *args, *[f"%{t}%" for t in short], limit * 3]).fetchall()
            else:
                sql = (f"SELECT doc_id, date, title, text FROM kb_note_fts WHERE 1=1{extra}"
                       + "".join(" AND text LIKE ?" for _ in short) + " ORDER BY date DESC LIMIT ?")
                rows = c.execute(sql, [*args, *[f"%{t}%" for t in short], limit * 3]).fetchall()
    except sqlite3.Error:
        return []
    out, seen = [], set()
    for doc_id, date, title, text in rows:
        if doc_id in seen:
            continue
        seen.add(doc_id)
        if not fq:
            i = text.find(short[0]) if short else 0
            text = ("…" if i > 48 else "") + text[max(0, i - 48):i + 96] + "…"
        out.append({"doc_id": doc_id, "date": date, "title": title, "excerpt": text})
        if len(out) >= limit:
            break
    return out


def read_note(doc_id: str, max_chars: int = 6000) -> dict | None:
    db = _notes_db()
    if not db or not doc_id:
        return None
    try:
        with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as c:
            row = c.execute("SELECT doc_id, date, title, body FROM kb_note WHERE doc_id = ?", (doc_id,)).fetchone()
    except sqlite3.Error:
        return None
    if not row:
        return None
    body = row[3]
    return {"doc_id": row[0], "date": row[1], "title": row[2], "body": body[:max_chars],
            "truncated": len(body) > max_chars}
