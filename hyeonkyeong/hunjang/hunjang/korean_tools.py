"""맞춤법·국어사전 도구. 저장소 tools/ 의 코드(바른 AI 클라이언트, 사전 캐시)를 그대로 쓰고,
키나 캐시가 없으면 목업으로 바꾼다(테스트·시연이 GPU·인터넷 없이도 돌게).

반환 형식은 tools/korean_mcp.py 의 MCP 도구와 같게 맞췄다.
  spellcheck(text) -> {ok, errors[{origin, revised, category, 이유, 규정, sentence}], backend}
  dict_lookup(word) -> {ok, match, items[{word, form, definition, url}], backend}
"""
import json
import os
import re
import sys

from .config import REPO, REPO_TOOLS

_sc = None


def _env(name):
    v = os.environ.get(name)
    if v:
        return v
    p = REPO / ".env"
    if p.exists():
        for line in open(p, encoding="utf8"):
            m = re.match(rf"\s*{name}\s*=\s*(.*)", line)
            if m:
                return m.group(1).strip().strip("\"'")
    return None


def _repo_spellcheck():
    global _sc
    if _sc is None:
        if str(REPO_TOOLS) not in sys.path:
            sys.path.insert(0, str(REPO_TOOLS))
        import spellcheck as sc   # tools/spellcheck.py (kiwipiepy 필요)
        _sc = sc
    return _sc


# ---------- 목업 맞춤법: 자주 틀리는 것 몇 가지 ----------
MOCK_RULES = [
    (r"(\S+)(할|될|볼|갈|올|쓸|알|살)수\b", r"\1\2 수", "SPACING", "'수'는 의존 명사이므로 앞말과 띄어 써야 한다.", "한글맞춤법 제42항"),
    (r"(\S*)(할|될|볼|갈|올|쓸|알|살|있을|없을)수(?=\s|$)", r"\1\2 수", "SPACING", "'수'는 의존 명사이므로 앞말과 띄어 써야 한다.", "한글맞춤법 제42항"),
    (r"되어진다", "된다", "GRAMMER", "'되다'에 '-어지다'를 겹쳐 쓴 이중 피동이다.", "표준 문법"),
    (r"되어지는", "되는", "GRAMMER", "'되다'에 '-어지다'를 겹쳐 쓴 이중 피동이다.", "표준 문법"),
    (r"할께", "할게", "TYPO", "'-ㄹ게'는 [께]로 소리 나도 '게'로 적는다.", "한글맞춤법 제53항"),
    (r"몇일", "며칠", "TYPO", "'며칠'이 표준어이다.", "한글맞춤법 제27항"),
    (r"왠지모르게", "왠지 모르게", "SPACING", "단어는 띄어 쓴다.", "한글맞춤법 제2항"),
    (r"않되", "안 되", "TYPO", "'안'은 부정 부사이므로 '안 되'로 쓴다.", "표준 문법"),
    (r"안되(?=[다요며고는지])", "안 되", "SPACING", "부정 부사 '안'은 띄어 쓴다.", "한글맞춤법 제2항"),
    (r"어의없", "어이없", "TYPO", "'어이없다'가 표준어이다.", "표준어 규정"),
    (r"금새", "금세", "TYPO", "'금시에'가 줄어든 말이므로 '금세'로 적는다.", "표준어 규정"),
    (r"뵈요", "봬요", "TYPO", "'뵈어요'의 준말은 '봬요'이다.", "한글맞춤법 제35항"),
]


def _split(text):
    return [s for s in re.findall(r"[^.?!\n]+[.?!]?", text) if s.strip()]


def mock_spellcheck(text):
    errors, seen = [], set()
    sents = _split(text)
    for si, sent in enumerate(sents):
        for pat, rep, cat, why, rule in MOCK_RULES:
            for m in re.finditer(pat, sent):
                origin = m.group(0)
                revised = re.sub(pat, rep, origin)
                if origin == revised or (si, origin) in seen:
                    continue
                seen.add((si, origin))
                errors.append({"origin": origin, "revised": revised, "category": cat, "이유": why, "규정": rule, "sentence": si})
    return {"ok": True, "errors": errors, "error_sentences": len({e["sentence"] for e in errors}),
            "total_sentences": len(sents), "notes": ["목업 맞춤법(규칙 몇 개)"], "backend": "mock"}


def spellcheck(text, mode="auto"):
    use_api = mode == "api" or (mode == "auto" and (_env("BAREUN_API_KEY") or _env("SPELLCHECK_API_KEY")))
    if use_api:
        try:
            sc = _repo_spellcheck()
            r = sc.check(text)
            if r["ok"]:
                per, unmapped, total = sc.mark_sentences(text, r["errors"])
                for k, es in per.items():
                    for e in es:
                        e["sentence"] = k
                errs = [e for es in per.values() for e in es] + unmapped
                return {"ok": True, "errors": [{k: e.get(k) for k in ("origin", "revised", "category", "이유", "규정", "sentence")} for e in errs],
                        "error_sentences": len(per), "total_sentences": total, "notes": r.get("notes", []), "backend": "bareun"}
            if mode == "api":
                return dict(r, backend="bareun")
        except Exception as e:  # noqa: BLE001
            if mode == "api":
                return {"ok": False, "errors": [], "notes": [f"맞춤법 API 실패: {type(e).__name__}: {e}"], "backend": "bareun"}
    return mock_spellcheck(text)


# ---------- 사전 ----------
MOCK_DICT = {
    "올리다": [{"word": "올리다", "form": "", "definition": "아래에서 위로 옮기거나 높이다.", "url": ""}],
    "늘리다": [{"word": "늘리다", "form": "", "definition": "수나 분량, 시간 등을 본디보다 많아지게 하다.", "url": ""}],
    "만들다": [{"word": "만들다", "form": "", "definition": "힘과 기술을 써서 목적하는 사물을 이루다.", "url": ""}],
    "설립하다": [{"word": "설립하다", "form": "", "definition": "단체나 기관 등을 새로 만들어 일으키다.", "url": ""}],
    "중요하다": [{"word": "중요하다", "form": "", "definition": "귀중하고 꼭 필요하다.", "url": ""}],
    "핵심적": [{"word": "핵심적", "form": "", "definition": "사물의 가장 중심이 되거나 중요한 부분이 되는 것.", "url": ""}],
    "판단력": [{"word": "판단력", "form": "", "definition": "사물을 올바르게 판단하는 능력.", "url": ""}],
}
_cache = None


def _norm(s):
    return s.replace("-", "").replace(" ", "")


def _load_cache():
    global _cache
    if _cache is None:
        p = REPO_TOOLS / "krdict_cache.json"
        _cache = json.load(open(p, encoding="utf8")) if p.exists() else []
    return _cache


def dict_lookup(word, num=5, mode="auto"):
    w = _norm((word or "").strip())
    if not w:
        return {"ok": False, "error": "빈 낱말"}
    num = max(1, min(int(num or 5), 30))
    es = _load_cache() if mode in ("auto", "cache") else []
    if es:   # tools/korean_mcp.py dict_lookup 과 같은 순서: 일치 → 앞부분 → 포함
        exact = [e for e in es if _norm(e["w"]) == w or _norm(e["alt"]) == w]
        pre = [e for e in es if e not in exact and _norm(e["w"]).startswith(w)] if len(exact) < num else []
        got = (exact + pre)[:num]
        if not got and len(w) >= 2:
            got = [e for e in es if w in _norm(e["w"])][:num]
        kind = "exact" if exact else ("prefix" if pre else ("contains" if got else "none"))
        return {"ok": True, "match": kind, "backend": "krdict_cache", "출처": "국립국어원 한국어기초사전",
                "items": [{"word": e["w"], "form": e["alt"], "definition": e["d"], "url": e["u"]} for e in got]}
    if mode == "cache":
        return {"ok": False, "error": "tools/krdict_cache.json 이 없다(python tools/korean_mcp.py 로 캐시를 먼저 만든다)"}
    items = MOCK_DICT.get(w) or MOCK_DICT.get(w + "다") or []
    return {"ok": True, "match": "exact" if items else "none", "items": items[:num], "backend": "mock"}
