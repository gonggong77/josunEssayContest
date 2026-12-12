"""같은 학생 답에 같은 칭찬을 되풀이하면(G08·G19) 씨앗을 바꿔 다시 뽑는다(12/12)."""
from hunjang.graph import chat_fresh, repeats

PRAISE = "옳거니! 자네가 말한 '환경을 지키는 일은 모두의 몫'이라는 생각, 바로 그것일세! 근거를 하나 더 붙이면 글이 더욱 단단해지겠구먼."
HIST = [{"role": "user", "content": "네"}, {"role": "assistant", "content": PRAISE}]


class Stub:
    temperature, seed = 0.3, 7

    def __init__(self, *replies):
        self.replies, self.gens = list(replies), []

    def chat(self, messages, tools, *, persona="hunjang", history=None, gen=None):
        self.gens.append(gen)
        return {"content": self.replies.pop(0), "tool_calls": []}


def test_repeats_exact_and_near():
    assert repeats(PRAISE, HIST)
    assert repeats(PRAISE.replace("옳거니!", "옳지!"), HIST)          # 거의 같음
    assert not repeats("좋네. 다음 수업으로 넘어가세.", HIST)
    assert not repeats("", HIST)


def test_chat_fresh_resamples_with_new_seed():
    llm = Stub(PRAISE, "허허, 이번 답은 앞 수업과 겹치니 다른 쪽에서 살펴보세.")
    out = chat_fresh(llm, [], [], HIST, "hunjang")
    assert out["resampled"] == 1 and out["content"].startswith("허허")
    assert llm.gens == [None, {"seed": 8, "temperature": 0.7}]


def test_chat_fresh_gives_up_after_two():
    llm = Stub(PRAISE, PRAISE, PRAISE)
    out = chat_fresh(llm, [], [], HIST, "hunjang")
    assert out["resampled"] == 2 and len(llm.gens) == 3


def test_chat_fresh_no_resample_when_new():
    llm = Stub("새로운 말일세.")
    assert chat_fresh(llm, [], [], HIST, "hunjang")["resampled"] == 0
