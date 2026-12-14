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


def main():
    for k, f in list(globals().items()):
        if k.startswith("test_") and callable(f):
            f()
            print("통과", k)
    print("모든 검사 통과")


if __name__ == "__main__":
    main()
