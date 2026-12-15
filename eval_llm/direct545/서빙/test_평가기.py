"""평가기 검사(GPU·인터넷·API 없이). 사용: python -X utf8 eval_llm/direct545/서빙/test_평가기.py

E1(2026-12-14 앱 QA): 문단 하나에 문장을 많이 나열한 글(sub_000036, 44문장)이 글 구조의 완결성 3점을 받았다.
→ params 구조보정 규칙으로 상한을 두고, 측정조건.구조보정에 보정 여부를 남긴다(문법 점수 방식처럼).
"""
import importlib.util
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location("평가기", HERE / "평가기.py")
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)
from common import CODES, load_params   # noqa: E402  (평가기가 sys.path에 넣었다)

TOPIC = "멸종 위기 동물을 위해 동물원을 유지해야 하는가? (800자 안팎)"
SHORT = ["동물원은 유지해야 한다.", "동물원은 멸종 위기 동물을 지킨다.", "아이들이 동물을 직접 볼 수 있다.", "동물원은 연구에 도움이 된다."]
LIST44 = " ".join(SHORT[i % 4] for i in range(44))                      # 한 문단, 44문장
PARAS44 = "\n".join(" ".join(SHORT[i % 4] for i in range(k, k + 11)) for k in range(0, 44, 11))   # 네 문단, 44문장


class 고정점수기:
    def __init__(self, s): self.s = s
    def __call__(self, prompt_text): return {"raw": "", "기댓값": {}, "probs": {}, "점수": dict(self.s)}


def 점수(ev):
    return {it["이름"]: it["score"] for it in ev["항목"]}


def test_구조보정_한문단_나열():
    P = load_params()
    ev = m.평가(TOPIC, LIST44, 점수기=고정점수기({c: 3 for c in CODES}), 설명="mock", P=P, 맞춤법="mock")
    s, 보정 = 점수(ev), ev["측정조건"]["구조보정"]
    cap = P["구조보정"]["상한"]
    assert s["글 구조의 완결성"] == cap and s["문단 내 구조의 적절성"] == cap, s
    assert s["구조의 일관성"] == 3 and s["주제의 명료성"] == 3, s          # 다른 항목은 건드리지 않는다
    assert 보정["적용"] is True and 보정["문단수"] == 1 and 보정["문장수"] == 44, 보정
    assert 보정["모델점수"] == {"글 구조의 완결성": 3, "문단 내 구조의 적절성": 3}, 보정
    assert "문단" in 보정["규칙"]
    # 설명도 보정된 점수로 했다(설명 점수와 평가 점수가 다르면 make_eval_json이 멈춘다)
    it = next(i for i in ev["항목"] if i["이름"] == "글 구조의 완결성")
    assert it["score"] == cap and it.get("요약")


def test_구조보정_문단_나눈_글은_그대로():
    ev = m.평가(TOPIC, PARAS44, 점수기=고정점수기({c: 3 for c in CODES}), 설명="mock", P=load_params(), 맞춤법="mock")
    s, 보정 = 점수(ev), ev["측정조건"]["구조보정"]
    assert s["글 구조의 완결성"] == 3 and s["문단 내 구조의 적절성"] == 3, s
    assert 보정["적용"] is False and 보정["문단수"] == 4 and "모델점수" not in 보정, 보정


def test_구조보정_이미_낮은_점수는_그대로():
    sc = {c: 3 for c in CODES}
    sc.update(org_essay=1, org_paragraph=2)
    ev = m.평가(TOPIC, LIST44, 점수기=고정점수기(sc), 설명="mock", P=load_params(), 맞춤법="mock")
    s, 보정 = 점수(ev), ev["측정조건"]["구조보정"]
    assert s["글 구조의 완결성"] == 1 and s["문단 내 구조의 적절성"] == 2, s
    assert 보정["적용"] is False and 보정["해당"] is True, 보정    # 조건에는 맞지만 낮출 점수가 없었다


def test_구조보정_설명에_사유를_준다():
    """Claude가 '왜 2점인지'를 문단 이야기로 설명할 수 있게, 보정 사유를 설명 메시지에 넣는다."""
    sys.path.insert(0, str(HERE.parent / "explain"))
    import json
    from explain import ONE_LINER_KEYS, NAME

    class 받기:
        def __init__(self): self.seen = []
        def ask(self, system, messages, schema):
            self.seen.append(messages[-1]["content"])
            raise RuntimeError("멈춤")
    f = 받기()
    try:
        m.평가(TOPIC, LIST44, 점수기=고정점수기({c: 3 for c in CODES}), 설명="claude", P=load_params(), 맞춤법="mock",
              explainer=f)
    except RuntimeError:
        pass
    assert f.seen and "[채점 참고]" in f.seen[0] and "문단" in f.seen[0].split("[채점 참고]")[1], f.seen


def test_분량_정보를_설명에_준다():
    """U8: 분량이 넘쳤는지 모자랐는지를 설명(한줄평)에 넘긴다."""
    class 받기:
        def __init__(self): self.seen = []
        def ask(self, system, messages, schema):
            self.seen.append(messages[-1]["content"])
            raise RuntimeError("멈춤")
    f = 받기()
    long = "\n".join(["가나다라마바사아자차카타파하 " * 6 + "끝이다."] * 9)   # 800자보다 많이
    try:
        m.평가(TOPIC, long, 점수기=고정점수기({c: 3 for c in CODES}), 설명="claude", P=load_params(), 맞춤법="mock", explainer=f)
    except RuntimeError:
        pass
    ref = f.seen[0].split("[참고 점수]")[1]
    assert "분량의 적절성" in ref and "넘침" in ref and "모자람" not in ref, ref


def test_설명_검사_기록():
    """설명 2회 시도: 호출마다 검사 결과(통과/실패 사유/사전 확인)를 측정조건.설명.호출에 남긴다."""
    u = m.설명_사용량({"calls": [
        {"model": "s", "stop_reason": "end_turn", "usage": {"input": 1, "output": 1}, "검사": "실패", "문제": ["org_essay: x"]},
        {"model": "s", "stop_reason": "end_turn", "usage": {"input": 1, "output": 1}, "검사": "통과"}]})
    assert u["호출"][0]["검사"] == "실패" and u["호출"][0]["문제"] == ["org_essay: x"], u
    assert u["호출"][1]["검사"] == "통과" and "문제" not in u["호출"][1], u


# ---------- E2(2026-12-15 재검사): 논제와 어긋난 글. sub_000048(동물원 글 × 역사 교과서 논제) vs sub_000050(같은 글 × 동물원 논제) ----------
ZOO = " ".join(SHORT[i % 4] for i in range(12))
T48 = "역사 교과서를 국정에서 검정으로 바꿔야 하는가?"
T50 = "동물원을 폐원하고 멸종 위기 동물을 자연 서식지에 돌려보내는 것이 옳은가?"


class 고정판정기:
    """논제별 '예'(논제에 답하는 글) 확률. 실제 값은 ws6 기본 모델이 048에 0.087, 050에 0.999를 냈다(검증_E2/결과.md)."""
    def __init__(self, p): self.p, self.seen = p, []
    def __call__(self, topic, text):
        self.seen.append(topic)
        if isinstance(self.p, Exception):
            raise self.p
        return self.p[topic]


def test_논제_어긋남_048_050():
    P, p = load_params(), {T48: 0.087, T50: 0.999}
    sc = {c: 3 for c in CODES}
    e48 = m.평가(T48, ZOO, 점수기=고정점수기(sc), 설명="mock", P=P, 맞춤법="mock", 관련판정기=고정판정기(p))
    e50 = m.평가(T50, ZOO, 점수기=고정점수기(sc), 설명="mock", P=P, 맞춤법="mock", 관련판정기=고정판정기(p))
    s48, s50, b = 점수(e48), 점수(e50), e48["측정조건"]["논제관련보정"]
    상한 = P["논제관련보정"]["상한"]
    assert s48["프롬프트 독해력"] == 상한["con_prompt"] == 1 and s48["주제의 명료성"] == 상한["con_clearance"], s48
    assert s50["프롬프트 독해력"] == 3 and s50["주제의 명료성"] == 3, s50
    assert {k: v for k, v in s48.items() if k not in ("프롬프트 독해력", "주제의 명료성")} == \
           {k: v for k, v in s50.items() if k not in ("프롬프트 독해력", "주제의 명료성")}
    assert b["적용"] is True and b["예확률"] == 0.087 and b["모델점수"] == {"프롬프트 독해력": 3, "주제의 명료성": 3}, b
    assert e50["측정조건"]["논제관련보정"]["적용"] is False and e50["측정조건"]["논제관련보정"]["예확률"] == 0.999


def test_논제_어긋남_사유를_설명에_준다():
    class 받기:
        def __init__(self): self.seen = []
        def ask(self, system, messages, schema):
            self.seen.append(messages[-1]["content"]); raise RuntimeError("멈춤")
    f = 받기()
    try:
        m.평가(T48, ZOO, 점수기=고정점수기({c: 3 for c in CODES}), 설명="claude", P=load_params(), 맞춤법="mock",
              explainer=f, 관련판정기=고정판정기({T48: 0.05}))
    except RuntimeError:
        pass
    note = f.seen[0].split("[채점 참고]")[1].split("[참고 점수]")[0]
    assert "프롬프트 독해력" in note and "논제" in note, note


def test_논제_어긋남_점수가_안_바뀐_항목에도_사유를_준다():
    """E2 후속(054): 명료성은 모델이 이미 2점이라 보정으로 바뀌지 않았지만, 설명에는 논제 어긋남 사유가 가야 한다."""
    class 받기:
        def __init__(self): self.seen = []
        def ask(self, system, messages, schema):
            self.seen.append(messages[-1]["content"]); raise RuntimeError("멈춤")
    f = 받기()
    sc = {c: 3 for c in CODES}
    sc["con_clearance"] = 2
    try:
        m.평가(T48, ZOO, 점수기=고정점수기(sc), 설명="claude", P=load_params(), 맞춤법="mock", explainer=f, 관련판정기=고정판정기({T48: 0.07}))
    except RuntimeError:
        pass
    note = f.seen[0].split("[채점 참고]")[1].split("[참고 점수]")[0]
    assert "주제의 명료성" in note and "프롬프트 독해력" in note and "논제" in note, note


def test_논제_판정_실패나_목업이면_그대로():
    sc = {c: 3 for c in CODES}
    ev = m.평가(T48, ZOO, 점수기=고정점수기(sc), 설명="mock", P=load_params(), 맞춤법="mock",
               관련판정기=고정판정기(m.평가기오류("vLLM 꺼짐")))
    b = ev["측정조건"]["논제관련보정"]
    assert 점수(ev)["프롬프트 독해력"] == 3 and b["적용"] is False and "실패" in b["판정"], b
    ev = m.평가(T48, ZOO, 점수기=고정점수기(sc), 설명="mock", P=load_params(), 맞춤법="mock")   # 점수기를 준(목업·시험) 경우 판정기 없음
    assert ev["측정조건"]["논제관련보정"]["판정"].startswith("안 함"), ev["측정조건"]["논제관련보정"]


def test_낱말겹침_048_050():
    P = load_params()["논제관련보정"]
    흔한 = m.흔한바이그램(P)
    assert m.낱말겹침(T48, ZOO, 흔한, P["최소바이그램"]) == 0
    assert m.낱말겹침(T50, ZOO, 흔한, P["최소바이그램"]) > 0.2
    assert m.낱말겹침("옳은가?", ZOO, 흔한, P["최소바이그램"]) is None   # 논제에 내용 낱말이 거의 없으면 판정하지 않음


def test_판정이_기준에_붙어도_겹침이_없으면_잡는다():
    """048의 '예' 확률은 기준에 붙어 있다(bf16 0.087~0.096, 4비트 0.124). 낱말 겹침이 0이면 두 번째 기준(4비트 0.5) 이하까지 잡는다."""
    sc = {c: 3 for c in CODES}
    for p, topic, want in ((0.4, T48, 1), (0.4, T50, 3), (0.6, T48, 3)):
        ev = m.평가(topic, ZOO, 점수기=고정점수기(sc), 설명="mock", P=load_params(), 맞춤법="mock", 관련판정기=고정판정기({topic: p}))
        assert 점수(ev)["프롬프트 독해력"] == want, (p, topic, ev["측정조건"]["논제관련보정"])
    b = ev["측정조건"]["논제관련보정"]
    assert b["낱말겹침"] == 0 and b["해당"] is False, b


def test_관련판정_확률_읽기():
    """vLLM top_logprobs에서 '예'·'아니' 토큰 확률로 '예' 비율을 낸다."""
    import math
    p = m.예확률({"예": math.log(0.6), "아니": math.log(0.2), "주": math.log(0.1)})
    assert abs(p - 0.75) < 1e-9
    assert m.예확률({"주": -1.0}) is None


def main():
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            print("통과", k)
    print("모든 검사 통과")


if __name__ == "__main__":
    main()
