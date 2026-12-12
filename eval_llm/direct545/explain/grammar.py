"""문법 항목 설명: 바른 맞춤법 API가 찾은 오류를 그대로 보여 준다 (LLM이 추측하지 않는다).

점수(exp_grammar)는 규칙으로 낸다(2026-12-11 사용자 결정, 학습설정 변경 기록): 바른 API가 찾은 오류가 있는 문장의 비율로
params.yaml "문법규칙"의 경계에 따라 0~3점. grammar_rule_score()가 계산하고, grammar_item()은 그 점수를 받아
"어느 문장의 어느 부분이 어떻게 틀렸는지"를 API 응답(원문·교정·이유·규정)으로 채운다.

grammar_rule_score(text, sentences, spell, rule)
                            -> {"score", "오류문장수", "문장수", "비율", "위치모름"} 또는 None(API 실패)

spellcheck(text)            바른 API 호출. josunEssayContest/tools/spellcheck.py 의 check()를 쓴다
                            (청크·세션·제시문 기호 거르기·세는 범주가 이미 정해져 있다). 키는 그 저장소 .env 의 SPELLCHECK_API_KEY.
grammar_item(text, sentences, score, spell)
                            -> {"code", "name", "score", "findings": [{"sentence", "quote", "problem", "revised", "category", "rule"}],
                                "summary", "source": "bareun", "api_ok"}
"""
import os
import sys
from collections import Counter
from pathlib import Path

TOOLS = Path(os.environ.get("JOSUN_TOOLS") or Path(__file__).resolve().parents[3] / "tools")   # 저장소 루트 tools/

CATEGORY_KO = {"GRAMMER": "어법", "WORD": "낱말 표기", "SPACING": "띄어쓰기", "STANDARD": "표준어",
               "TYPO": "오탈자", "FOREIGN_WORD": "외래어 표기", "CONFUSABLE_WORDS": "헷갈리는 말", "SENTENCE": "문장 호응"}


def spellcheck(text):
    sys.path.insert(0, str(TOOLS))
    import spellcheck as sc   # noqa: E402  (josunEssayContest/tools)
    return sc.check(text)


def sentence_starts(text, sentences):
    """문장마다 원문 안 (시작, 끝). 분리기는 글자를 바꾸지 않으므로 차례로 찾으면 된다. 못 찾으면 None."""
    spans, cur = {}, 0
    for i, s in sentences:
        k = text.find(s, cur)
        if k < 0:
            spans[i] = None
            continue
        spans[i] = (k, k + len(s)); cur = k + len(s)
    return spans


def _sentence_of(offset, origin, spans, sentences):
    if offset is not None:
        for i, sp in spans.items():
            if sp and sp[0] <= offset < sp[1]:
                return i
    hits = [i for i, s in sentences if origin and origin in s]
    return hits[0] if len(hits) == 1 else 0   # 위치를 모르면 0(문장 미상)


def grammar_rule_score(text, sentences, spell, rule):
    """오류 문장 비율 → 0~3점. 문장은 앱과 같은 분리기 결과 [(번호, 문장)].
    위치를 모르는 오류(문장에 붙지 않음)는 하나마다 오류 문장 하나로 센다(문장 수를 넘지 않게). 학생에게 불리한 쪽이지만
    오류를 빠뜨리지 않기 위해서다. API가 실패하면 None."""
    if not spell or not spell.get("ok"):
        return None
    n = len(sentences)
    if n == 0:
        return None
    spans = sentence_starts(text, sentences)
    hit, 모름 = set(), 0
    for e in spell["errors"]:
        k = _sentence_of(e["offset"], e["origin"], spans, sentences)
        if k:
            hit.add(k)
        else:
            모름 += 1
    m = min(n, len(hit) + 모름)
    r = m / n
    if m <= rule["3점_오류문장수"]:
        s = 3
    elif r < rule["2점_비율미만"]:
        s = 2
    elif r <= rule["1점_비율이하"]:
        s = 1
    else:
        s = 0
    return {"score": s, "오류문장수": m, "문장수": n, "비율": round(r, 4), "위치모름": 모름}


def grammar_item(text, sentences, score, spell):
    base = {"code": "exp_grammar", "name": "문법의 정확성", "score": score, "source": "bareun"}
    if not spell or not spell.get("ok"):
        return {**base, "api_ok": False, "findings": [],
                "summary": "맞춤법 검사를 하지 못해서 틀린 곳을 보여 줄 수 없어요.",
                "notes": (spell or {}).get("notes", ["맞춤법 검사 결과 없음"])}
    spans = sentence_starts(text, sentences)
    findings = []
    for e in spell["errors"]:
        cat = CATEGORY_KO.get(e["category"], e["category"])
        why = (e.get("이유") or "").strip()
        problem = f"[{cat}] '{e['origin']}' → '{e['revised']}'" + (f": {why}" if why else "")
        findings.append({"sentence": _sentence_of(e["offset"], e["origin"], spans, sentences), "quote": e["origin"],
                         "revised": e["revised"], "category": cat, "problem": problem, "rule": e.get("규정", "")})
    findings.sort(key=lambda f: (f["sentence"] == 0, f["sentence"]))
    if findings:
        by = Counter(f["category"] for f in findings)
        n_sent = len({f["sentence"] for f in findings if f["sentence"]})
        summary = (f"맞춤법 검사에서 {len(findings)}곳({', '.join(f'{k} {v}곳' for k, v in by.most_common())})이 걸렸어요. "
                   f"{n_sent}개 문장에 있어요.")
    else:
        summary = "맞춤법 검사에서 틀린 곳이 나오지 않았어요."
    return {**base, "api_ok": True, "findings": findings, "summary": summary}
