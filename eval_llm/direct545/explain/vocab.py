"""단어 사용 항목 근거: 한국어기초사전(국립국어원) 뜻풀이로 확인한다.

사전 자료는 DICTIONARY_API_KEY로 한국어기초사전 API에서 전체를 내려받은 로컬 캐시
(josunEssayContest/tools/krdict_cache.json, korean_mcp.py build_cache)다. 조회는 캐시에서 하므로 호출 비용이 없다.
캐시가 없으면 `python tools/korean_mcp.py`(저장소 루트)의 build_cache()로 만든다.

lookup(word)            -> [{"word", "form", "definition", "url"}]  표제어가 정확히 같은 것만(동형이의어는 여러 건)
check_findings(items, text)
                        -> (문제 목록, {낱말: 뜻풀이 목록})  exp_vocab 지적의 word·better 가 사전에 있는지 본다
attach(items, lookups, text)
                        exp_vocab 지적마다 사전 뜻풀이(원문 그대로)와 글 안 등장 횟수를 붙인다
"""
import json
import os
from pathlib import Path

CACHE = Path(os.environ.get("KRDICT_CACHE") or Path(__file__).resolve().parents[3] / "tools" / "krdict_cache.json")
CODE = "exp_vocab"
_entries = None


def _norm(s):
    return (s or "").replace("-", "").replace(" ", "").replace("^", "").strip()


def _load():
    global _entries
    if _entries is None:
        if not CACHE.exists():
            raise FileNotFoundError(f"사전 캐시가 없다: {CACHE} (korean_mcp.py build_cache 로 만든다)")
        _entries = {}
        for e in json.loads(CACHE.read_text(encoding="utf-8")):
            for k in {_norm(e["w"]), _norm(e["alt"])} - {""}:
                _entries.setdefault(k, []).append(e)
    return _entries


def lookup(word, num=5):
    return [{"word": e["w"], "form": e["alt"], "definition": e["d"], "url": e["u"]} for e in _load().get(_norm(word), [])[:num]]


def _vocab_findings(items):
    for it in items:
        if it["code"] == CODE:
            yield from it["findings"]


def check_findings(items, text):
    probs, found = [], {}
    for k, f in enumerate(_vocab_findings(items), 1):
        w, b = (f.get("word") or "").strip(), (f.get("better") or "").strip()
        if f.get("sentence") and not w:
            probs.append(f"exp_vocab 지적 {k}: word(문제 낱말의 기본형)가 비었다")
        for label, x in (("word", w), ("better", b)):
            if not x:
                continue
            hits = lookup(x)
            if hits:
                found[x] = hits
            else:
                probs.append(f"exp_vocab 지적 {k}: {label} '{x}'가 한국어기초사전 표제어에 없다. 사전 표제어(기본형, 예: '올렸다'→'올리다')로 적는다")
    return probs, found


def grounding_message(lookups):
    lines = ["아래는 exp_vocab 지적에 나온 낱말의 한국어기초사전 뜻풀이다(국립국어원, 원문 그대로)."]
    for w, hits in lookups.items():
        for h in hits:
            lines.append(f"- {h['word']}{('(' + h['form'] + ')') if h['form'] else ''}: {h['definition']}")
    lines += ["", "이 뜻풀이에 비추어 exp_vocab의 지적을 다시 확인하라. problem은 뜻풀이에 근거해 왜 그 상황에 맞지 않는지 쓴다.",
              "뜻풀이로 보아 맞게 쓴 낱말이면 그 지적은 뺀다(2점 이하이면 지적은 1개 이상 남긴다). 다른 항목은 그대로 두고 전체를 다시 내라."]
    return "\n".join(lines)


def attach(items, lookups, text):
    for f in _vocab_findings(items):
        f["dictionary"] = {x: lookups.get(x) or lookup(x) for x in (f.get("word"), f.get("better")) if x}
        if f.get("quote"):
            f["count_in_essay"] = text.count(f["quote"]) if text else None
    for it in items:
        if it["code"] == CODE:
            it["source"] = "claude+krdict"
