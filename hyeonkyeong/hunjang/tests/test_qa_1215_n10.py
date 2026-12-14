"""12/15 3차: N10(059 분량 수업 첫 말), 겹치는 맞춤법 오류, 골든 B G14 도식 정답지 판정 불가(v2) 재현."""
import json

from hunjang import config, diagram_key
from hunjang import diagram_templates as dt
from hunjang.fill import fill_volume
from hunjang.graph import apply_rules, volume_first
from hunjang.tools import merge_overlaps

N10_SAY = ("자네 글은 520자로, 제시한 800자보다 너무 짧구먼. 그래서 이 항목은 '하'로 보았네. 800자에 맞추려면 약 2800자(8000-5200)를 더 써야 하네. "
           "이것만 챙겨도 글이 한결 또렷해지네. 이 항목은 이만하면 되었네. 그럼 800자에 맞추려면 몇 자쯤 더 써야 하겠나?")


def _vol_state():
    tool = {"lesson_id": "L3", "items": ["분량의 적절성"], "글자수": 520, "제시분량": 800}
    return {"eval_json": {}, "active_lesson": "L3", "done_lessons": [{"lesson_id": "L1", "items": ["x"]}],
            "messages": [{"role": "user", "content": "[알림]"}, {"role": "assistant", "speaker": "hunjang", "content": "",
                          "tool_calls": [{"id": "c1", "name": "teach_content", "arguments": {"lesson_id": "L3"}}]},
                         {"role": "tool", "name": "teach_content", "tool_call_id": "c1", "content": json.dumps(tool, ensure_ascii=False)}]}


def test_n10_volume_first_turn_facts_and_one_question():
    t, _, note = apply_rules(_vol_state(), "hunjang", N10_SAY, [])
    assert t == "자네 글은 520자로, 제시한 800자보다 너무 짧구먼. 그래서 이 항목은 '하'로 보았네. 그럼 800자에 맞추려면 몇 자쯤 더 써야 하겠나?"
    assert "2800" not in t and "280" not in t and "이만하면" not in t and t.count("?") == 1 and note["volume_first"]
    assert volume_first("", 520, 800).startswith("자네 글은 520자로, 제시한 800자보다 너무 짧구먼.")


def test_n10_digit_fix_includes_gap():
    out, ch = fill_volume("자네 글은 520자이고 800자보다 2800자가 모자라네.", {"글자수": 520, "제시분량": 800})
    assert "280자가 모자라네" in out and ch == [("2800자", "280자")]


def test_n10_no_closing_phrase_on_asking_turn():
    st = {"eval_json": {}, "active_lesson": "L1", "done_lessons": [], "messages": [{"role": "user", "content": "몰라요"}]}
    t, _, note = apply_rules(st, "hunjang", "괜찮네. 이 항목은 이만하면 되었네. 그 문장의 첫 낱말만 바꾼다면 무엇으로 시작하겠나?", [])
    assert "이만하면" not in t and note.get("closing_dropped")
    t2, _, _ = apply_rules(st, "hunjang", "좋네. 이 항목은 이만하면 되었네.", [{"id": "c", "name": "complete_lesson", "arguments": {"lesson_id": "L1"}}])
    assert "이만하면" in t2   # 끝내는 차례에는 그대로


def test_overlapping_spell_errors_merged():
    e = [{"origin": "모른척", "revised": "모른 척", "이유": "'척'은 의존 명사라 띄어 씀.", "sentence": 2},
         {"origin": "척 하는", "revised": "척하는", "이유": "'척하다'는 보조 용언이라 붙여 씀.", "sentence": 2}]
    m = merge_overlaps(e, "그는 모른척 하는 친구였다.")
    assert len(m) == 1 and m[0]["origin"] == "모른척 하는" and m[0]["revised"] == "모른 척하는"
    assert len(merge_overlaps(e, "그는 모른척 했다. 척 하는 사람.")) == 2   # 글에 붙어 있지 않으면 그대로


# ---------- 골든 B G14: v2가 일화형 글을 판정 불가로 냄(Claude 실제 호출로 재현) ----------
def test_g14_serving_uses_v3_and_v3_allows_anecdote(monkeypatch):
    monkeypatch.setenv("HUNJANG_OVERRIDES", str(config.ROOT / "serving_4090.yaml"))
    assert diagram_key.settings(config.load_params())["프롬프트"] == "v3"
    v3 = config.load_prompt("diagram_key", "v3")
    assert "경험담·일화가 중심인 글도 판정한다" in v3 and "'경험만 서술했다'는 undecidable 의 이유가 아니다" in v3


class _Maker:
    """첫 답은 판정 불가, 되물으면 요약·설명형(G14 v2에서 Claude가 낸 판정 이유 그대로)."""
    name = "claude"

    def __init__(self, second):
        self.second, self.asked = second, []

    def ask(self, system, messages):
        self.asked.append(messages)
        if len(self.asked) == 1:
            raw = {"type": "undecidable", "type_reason": "입장·근거·해결 방안 등 논증 구조 없이 개인 경험담과 그에 대한 느낌만 서술되어 있어 6유형 중 중심 짜임을 읽기 어려움",
                   "relation": "해당 없음", "nodes": [], "outside": []}
        else:
            raw = self.second
        t = json.dumps(raw, ensure_ascii=False)
        return t, t, {"usage": {}}


def test_undecidable_with_enough_sentences_is_asked_once_more():
    sents = [(i, f"문장 {i}이다.") for i in range(1, 11)]
    second = {"type": "summary", "type_reason": "경험에서 깨달은 점이 중심", "relation": "병렬", "nodes": [
        {"id": "n1", "role": "target", "text": "영국 식당에서 겪은 일", "missing": False, "sentences": [1], "to": [], "tag": ""},
        {"id": "n2", "role": "main", "text": "차별 앞에서 본 연대와 권력", "missing": False, "sentences": [8], "to": [], "tag": ""},
        {"id": "n3", "role": "feature", "text": "매니저가 보여 준 연대", "missing": False, "sentences": [9], "to": ["n2"], "tag": ""},
        {"id": "n4", "role": "feature", "text": "가볍게 떠나는 불통의 권력", "missing": False, "sentences": [10], "to": ["n2"], "tag": ""},
        {"id": "n5", "role": "synthesis", "text": "", "missing": True, "sentences": [], "to": [], "tag": ""}], "outside": []}
    P = config.load_params(overrides={"도식정답지.최대시도": 3})
    mk = _Maker(second)
    key, meta = diagram_key.make_answer_key("논제", sents, P, maker=mk)
    assert key["type"] == "summary" and len(mk.asked) == 2 and meta["notes"][0]["undecidable_retry"]
    assert "undecidable 로 두지 말고" in mk.asked[1][-1]["content"]
    # 짧은 글(4문장)은 되묻지 않고 판정 불가 그대로
    mk2 = _Maker(second)
    key2, _ = diagram_key.make_answer_key("논제", sents[:4], P, maker=mk2)
    assert key2["type"] == dt.UNDECIDABLE and len(mk2.asked) == 1
