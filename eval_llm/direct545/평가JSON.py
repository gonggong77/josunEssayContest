"""평가 LLM(direct545) 점수 + 설명(Claude Sonnet·바른 API·한국어기초사전) → 훈장님이 받는 "평가JSON".

형식은 C:/josunContest/평가JSON예시.json(= 훈장님 hunjang/evaljson.py가 읽는 자리)을 따른다.
  - 항목 11개(훈장님 루브릭 순서·이름·영역). 평가 모델이 10개를 채점하고, 분량의 적절성은 코드로 잰다.
  - 사고의 창의성도 평가 모델 점수를 쓴다(545 교사 점수로 직접 배웠으므로, 2026-12-10 사용자 결정).
  - 문법의 정확성: 점수는 바른 API 오류 문장 비율로 규칙 채점(2026-12-11 사용자 결정, 서빙/평가기.py), 근거는 바른 API 결과.
  - 근거: 지적(판정 "보완할 점"), 3점 항목의 잘한 점(판정 "잘한 점"), 단어는 "단어 부적절"/"바꿀 수 있는 반복"+사전,
          문법은 "오류"+출처·범주·규정.
  - 한줄평: Sonnet 설명 호출에서 같이 쓴 영역별 한 문장.

조립(make_eval_json)은 모델·API 없이 돈다. 점수 내기·설명 부르기는 서빙 쪽(평가기)이 한다.
"""
import re

from common import CODES, ITEMS, NAME

# 훈장님 hunjang/rubric.py ITEMS와 같은 순서·이름·영역
HUNJANG_ITEMS = [("문법의 정확성", "표현"), ("단어 사용의 적절성", "표현"), ("문장 표현의 적절성", "표현"),
                 ("문단 내 구조의 적절성", "구성"), ("글 구조의 완결성", "구성"), ("구조의 일관성", "구성"),
                 ("분량의 적절성", "구성"), ("주제의 명료성", "내용"), ("설명의 구체성", "내용"),
                 ("사고의 창의성", "내용"), ("프롬프트 독해력", "내용")]
AREA_KO = {"org": "구성", "cont": "내용", "exp": "표현"}
CODE_OF = {NAME[c]: c for c in CODES}
SCHEMA_VERSION = "0.1"

assert {n for n, _ in HUNJANG_ITEMS} == set(CODE_OF) | {"분량의 적절성"}
assert all(dict(HUNJANG_ITEMS)[NAME[c]] == AREA_KO[g] for c, _, g, _ in ITEMS)


def wongoji_count(text, cols=20):
    """원고지 글자 수: 20칸 원고지에 놓았을 때 마지막 글자가 놓인 칸 번호(문단 첫 칸 들여쓰기, 띄어쓰기 한 칸,
    줄 첫 칸 띄어쓰기 생략, 문단 끝 남은 칸 비움). 훈장님 hunjang/wongoji.py·앱 Wongoji.tsx wongojiCount와 같은 규칙."""
    n = last = 0
    paras = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for pi, p in enumerate(paras):
        n += 1
        for ch in p:
            if ch == " " and n % cols == 0:
                continue
            n += 1
            if ch.strip():
                last = n
        if pi < len(paras) - 1:
            if n % cols:  # 줄을 꽉 채운 문단이면 줄바꿈 칸·빈 줄 없이 바로 다음 줄에서 시작한다
                n += 1  # 줄바꿈 자리
                n += -n % cols
    return last


def volume_item(text, topic_text):
    """분량의 적절성: 훈장님 hunjang/llm_evaluator.volume_item과 같은 규칙(제시 분량 ±10/20/30%, 없으면 800자)."""
    m = re.search(r"(\d{3,4})\s*자", topic_text or "")
    target = int(m.group(1)) if m else 800
    chars = wongoji_count(text)
    diff = (chars - target) / target
    sc = 3 if abs(diff) <= 0.1 else 2 if abs(diff) <= 0.2 else 1 if abs(diff) <= 0.3 else 0
    return {"이름": "분량의 적절성", "영역": "구성", "유형": "코드", "score": sc, "measured": True, "구간상태": "임시",
            "근거": [], "글자수": chars, "제시분량": target, "차이": round(diff, 2)}


def _dict_entry(hits, word):
    h = (hits or [None])[0]
    return {"낱말": word, "뜻풀이": h["definition"], "url": h["url"]} if h else {"낱말": word, "뜻풀이": None, "url": None}


def _evidence(code, it):
    out = []
    for f in it.get("findings") or []:
        g = {"문장": f.get("sentence", 0), "인용": f.get("quote", ""), "판정": "보완할 점", "이유": f.get("problem", "")}
        if code == "exp_grammar":
            g.update({"판정": "오류", "출처": "바른AI", "범주": f.get("category"), "규정": f.get("rule"), "교정": f.get("revised")})
        elif code == "exp_vocab":
            word, better = f.get("word") or "", f.get("better") or ""
            g["판정"] = "단어 부적절" if better else "바꿀 수 있는 반복"
            dic = f.get("dictionary") or {}
            if word:
                g["사전"] = _dict_entry(dic.get(word), word)
            if better:
                g["바꿀말"] = _dict_entry(dic.get(better), better)
            if f.get("count_in_essay") is not None:
                g["글안_횟수"] = f["count_in_essay"]
        out.append(g)
    for s in it.get("strengths") or []:
        out.append({"문장": s.get("sentence", 0), "인용": s.get("quote", ""), "판정": "잘한 점", "이유": s.get("good", "")})
    return out


def make_eval_json(topic_text, text, sentences, scores, explanation=None, topic_id="T-direct545", 측정조건=None):
    """scores: {코드: 0~3 또는 None(미평가)}  평가 모델(또는 게이트가 고른 floor) 점수.
    explanation: explain.explain_scores()의 첫 반환값 {"items": [...], "한줄평": {...}}. 없으면 근거 없이 점수만.
    sentences: [(번호, 문장)] 설명에 쓴 것과 같은 문장 분리 결과."""
    ex = {it["code"]: it for it in (explanation or {}).get("items", [])}
    by = {"분량의 적절성": volume_item(text, topic_text)}
    for c in CODES:
        name, s = NAME[c], scores.get(c)
        it = {"이름": name, "영역": dict(HUNJANG_ITEMS)[name], "유형": "평가LLM", "score": s, "measured": s is not None,
              "구간상태": "임시", "근거": []}
        e = ex.get(c)
        if e is not None:
            if e.get("score") is not None and e["score"] != s:
                raise ValueError(f"{c}: 설명의 점수 {e['score']}와 평가 점수 {s}가 다르다")
            it["근거"] = _evidence(c, e)
            it["요약"] = e.get("summary", "")
            it["설명출처"] = e.get("source")
            if c == "exp_grammar":
                it["맞춤법검사"] = "성공" if e.get("api_ok", True) else "실패"
        by[name] = it
    items = [by[n] for n, _ in HUNJANG_ITEMS]
    areas = {}
    for it in items:
        if it["measured"]:
            areas.setdefault(it["영역"], []).append(it["score"])
    한줄평 = {k: v for k, v in ((explanation or {}).get("한줄평") or {}).items() if v}
    return {
        "schema_version": SCHEMA_VERSION,
        "논제": {"id": topic_id, "text": topic_text},
        "답안": {"text": text, "글자수": wongoji_count(text), "문장": [{"i": int(i), "text": t} for i, t in sentences]},
        "측정조건": {"평가기": "direct545", "문장분리": "tools/split_sentences.py", **(측정조건 or {})},
        "항목": items,
        "영역": {a: {"평균": round(sum(v) / len(v), 2)} for a, v in areas.items()},
        "한줄평": 한줄평,
    }
