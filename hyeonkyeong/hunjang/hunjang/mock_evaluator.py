"""목업 평가기: 평가 LLM이 생기기 전까지 평가 JSON을 흉내 낸다(형식은 hyeonkyeong/평가JSON예시.json).

점수는 간단한 규칙으로 매긴다(진짜 평가가 아니다). 목적은 앱·훈장님 흐름을 끝까지 돌리고,
'고친 글을 다시 평가'했을 때 점수가 바뀌는 것을 보여 주는 것이다. 평가 JSON의 "측정조건.모델"에 "mock"을 적는다.
"""
import re

from . import korean_tools
from .rubric import ITEMS
from .wongoji import wongoji_count

CONJ = ("그러나", "하지만", "따라서", "그러므로", "또한", "그리고", "왜냐하면", "예를 들어", "예컨대", "반면", "결국", "즉", "게다가", "물론")
CLAIM_WORDS = ("생각한다", "해야 한다", "필요하다", "주장", "입장", "바람직")
CONCL = ("따라서", "그러므로", "결국", "이처럼", "결론적으로", "요컨대")


def split_sentences(text):
    try:
        import sys
        from .config import REPO_TOOLS
        if str(REPO_TOOLS) not in sys.path:
            sys.path.insert(0, str(REPO_TOOLS))
        from split_sentences import split_sentences as ss   # 평가 LLM과 같은 문장 분리기(kiwipiepy)
        return ss(text)
    except Exception:  # noqa: BLE001
        return [s.strip() for s in re.findall(r"[^.?!\n]+[.?!]?", text) if s.strip()]


def _clip(x):
    return max(0, min(3, int(x)))


def evaluate(topic_text, text, topic_id="T-mock"):
    sents = split_sentences(text)
    n = max(1, len(sents))
    m = re.search(r"(\d{3,4})\s*자", topic_text or "")
    target = int(m.group(1)) if m else 800
    chars = wongoji_count(text)
    sc = korean_tools.spellcheck(text, "mock")
    err_sent = sc.get("error_sentences", 0)
    ratio_err = err_sent / n
    words = re.findall(r"[가-힣]{2,}", text)
    ttr = len(set(words)) / max(1, len(words))
    conj = sum(1 for s in sents if s.startswith(CONJ))
    has_claim = any(w in text for w in CLAIM_WORDS)
    has_concl = bool(sents) and sents[-1].startswith(CONCL)
    examples = sum(1 for s in sents if re.search(r"예를 들어|예컨대|실제로|사례|경우", s))
    diff = (chars - target) / target
    lens = [len(s) for s in sents]
    long_ratio = sum(1 for L in lens if L > 90 or L < 8) / n

    scores = {
        "문법의 정확성": 3 if err_sent == 0 else (2 if ratio_err <= 0.1 else (1 if ratio_err <= 0.3 else 0)),
        "단어 사용의 적절성": _clip(round(ttr * 4 - 0.2)),
        "문장 표현의 적절성": 3 if long_ratio == 0 else (2 if long_ratio < 0.2 else 1),
        "문단 내 구조의 적절성": 3 if has_claim and n >= 5 else (2 if has_claim else 1),
        "글 구조의 완결성": 3 if has_claim and has_concl and n >= 5 else (2 if has_claim and (has_concl or n >= 6) else (1 if has_claim else 0)),
        "구조의 일관성": _clip(1 + min(2, conj)),
        "분량의 적절성": 3 if abs(diff) <= 0.1 else (2 if abs(diff) <= 0.2 else (1 if abs(diff) <= 0.3 else 0)),
        "주제의 명료성": 3 if has_claim and n >= 4 else (2 if has_claim else 1),
        "설명의 구체성": _clip(1 + examples),
        "사고의 창의성": 2 if re.search(r"오히려|새롭게|다른 시각|관점|반대로", text) else 1,
        "프롬프트 독해력": 2 if has_claim else 1,
    }
    items = []
    for name, area in ITEMS:
        it = {"이름": name, "영역": area, "score": scores[name], "measured": True, "구간상태": "목업", "근거": []}
        if name == "문법의 정확성":
            it["근거"] = [{"문장": e["sentence"] + 1, "인용": e["origin"], "판정": "오류", "이유": e["이유"], "출처": "목업", "규정": e["규정"]}
                        for e in sc["errors"][:5]]
        elif name == "단어 사용의 적절성":
            from collections import Counter
            cnt = Counter(re.findall(r"[가-힣]{2,}", text))
            top = [(w, c) for w, c in cnt.most_common(5) if c >= 3]
            if top:
                w, c = top[0]
                si = next((i for i, s_ in enumerate(sents, 1) if w in s_), 0)
                it["근거"] = [{"문장": si, "인용": w, "판정": "바꿀 수 있는 반복", "이유": f"'{w}'을(를) {c}번 되풀이했다. 다른 표현으로 바꿀 수 있다."}]
        elif name == "분량의 적절성":
            it.update({"글자수": chars, "제시분량": target, "차이": round(diff, 2)})
        elif name == "글 구조의 완결성":
            it["근거"] = [{"문장": n, "인용": sents[-1] if sents else "", "판정": "마무리: " + ("있음" if has_concl else "약함"),
                         "이유": "글 끝에서 주장을 다시 정리했다." if has_concl else "마무리에서 앞의 내용을 정리하는 문장이 뚜렷하지 않다."}]
        elif name == "설명의 구체성" and scores[name] <= 1:
            it["근거"] = [{"문장": 0, "인용": "후보 없음", "판정": "구체적 아님", "이유": "사례나 구체적인 까닭을 든 문장이 거의 없다."}]
        elif name == "사고의 창의성" and scores[name] <= 1:
            it["근거"] = [{"문장": 0, "인용": "후보 없음", "판정": "관점 전환 없음", "이유": "자기만의 새로운 시각이 드러나지 않는다."}]
        items.append(it)
    areas = {}
    for name, area in ITEMS:
        areas.setdefault(area, []).append(scores[name])
    return {
        "schema_version": "0.1",
        "논제": {"id": topic_id, "text": topic_text},
        "답안": {"text": text, "글자수": chars, "문장": [{"i": i, "text": s} for i, s in enumerate(sents, 1)]},
        "측정조건": {"모델": "mock", "비고": "평가 LLM이 생기기 전 임시 목업 평가기(규칙 기반)"},
        "항목": items,
        "영역": {a: {"평균": round(sum(v) / len(v), 2)} for a, v in areas.items()},
        "한줄평": {"전반": "목업 평가기로 매긴 점수입니다."},
    }
