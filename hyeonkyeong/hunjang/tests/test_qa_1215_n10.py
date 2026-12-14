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
    assert diagram_key.settings(config.load_params())["프롬프트"] == "v4"   # G12(4문장) 뒤 v4
    for v in ("v3", "v4"):
        txt = config.load_prompt("diagram_key", v)
        assert "경험담·일화가 중심인 글도 판정한다" in txt and "'경험만 서술했다'는 undecidable 의 이유가 아니다" in txt


def test_g12_v4_short_essay_not_undecidable_by_count():
    v4 = config.load_prompt("diagram_key", "v4")
    assert "다섯 문장" not in v4 and "두 문장 이하" in v4 and "문장 수가 적다는 것만으로는 undecidable 의 이유가 아니다" in v4
    assert diagram_key.UNDECIDABLE_MIN == 3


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
    # 골든 G12: 4문장 글도 되묻는다
    second4 = json.loads(json.dumps(second).replace("[8]", "[2]").replace("[9]", "[3]").replace("[10]", "[4]"))
    mk4 = _Maker(second4)
    key4, _ = diagram_key.make_answer_key("논제", sents[:4], P, maker=mk4)
    assert key4["type"] == "summary" and len(mk4.asked) == 2
    # 두 문장 글은 되묻지 않고 판정 불가 그대로
    mk2 = _Maker(second)
    key2, _ = diagram_key.make_answer_key("논제", sents[:2], P, maker=mk2)
    assert key2["type"] == dt.UNDECIDABLE and len(mk2.asked) == 1


# ---------- N11(4차, sub_000062 s_2fdf58c7 #9): 줄여 따온 학생 답을 글 문장으로 채움 ----------
def test_n11_clipped_quote_prefers_last_student_answer():
    from qa1214_util import eval_of
    from hunjang import evaljson
    from hunjang.fill import fill_quotes
    ev = eval_of("sub_000062")
    sents = evaljson.sentences(ev)
    assert any(t.startswith("식당에서 로봇이 음식을 가져다주는 것을 본 적이 있다") for _, t in sents)   # 앞부분이 같은 글 문장
    said = ["네, 배우겠습니다", "신기했다 로봇이 식판을 나르는 모습이", "식당에서 로봇이 음식을 가져다주는 모습을 보고 무척 신기했다."]
    out, ch = fill_quotes("옳거니, '식당에서 로봇이 음식을 가져다주…'라면 충분하네.", sents, said)
    assert out == "옳거니, '식당에서 로봇이 음식을 가져다주는 모습을 보고 무척 신기했다'라면 충분하네." and len(ch) == 1
    # 408ca1c 본디 목적: 학생 답과 무관한 글 문장 조각은 글에서 채운다
    out2, _ = fill_quotes("자네 글의 11번째 문장 '식당에서 로봇이 음식을…'를 다시 보게.", sents, said[:2])
    assert "식당에서 로봇이 음식을 가져다주는 것을 본 적이 있다" in out2
    # 한 곳에서 서로 다른 문장이 둘 걸리면 채우지 않는다
    two = ["로봇이 좋다. 로봇이 무섭다."]
    assert fill_quotes("'로봇이…'라 했구먼.", [], two)[1] == []


# ---------- N12(5차, sub_000065 s_7e1c3476 #6~#7): 내용으로 '어렵다'를 쓴 맞는 답을 '모름'으로 봄 ----------
N12_ANSWER = "수업 시간에 휴대폰을 보면 선생님 말씀이 귀에 들어오지 않아 공부에 집중하기 어렵다."


def test_n12_content_words_not_unsure():
    from test_qa_1215 import _lesson_state
    from hunjang.tools import completion_block, is_unsure, weak_answer
    st, _ = _lesson_state("sub_000065", "문장 표현의 적절성", [N12_ANSWER],
                          asked="자네 글의 2번째 문장 '수업 시간에 휴대폰을 보면 공부에 집중할 수 없기 때문이다'를 다시 보게. 이 문장을 다른 짜임으로 바꿔 써 보겠나?")
    assert weak_answer(N12_ANSWER, "문장 표현의 적절성", st) is None
    assert completion_block(st, "L1") is None
    for a in ("모르는 사람에게도 친절해야 한다.", "어려운 이웃을 도와야 한다.", "길을 몰라 헤매는 사람을 도왔다.", "공부에 집중하기 어렵습니다."):
        assert not is_unsure(a), a


def test_n12_real_unsure_still_caught():
    from test_qa_1215 import _lesson_state
    from hunjang.tools import is_unsure, volume_answer_ok, weak_answer
    for a in ("어려워요", "모르겠습니다", "잘 모르겠어요 어려워요", "몰라요", "글쎄요", "힌트 주세요", "너무 어렵습니다.",
              "주제가 뭔지 잘 모르겠어요.", "어떻게 바꿔야 할지 모르겠다.", "못하겠어요"):
        assert is_unsure(a), a
        st, _ = _lesson_state("sub_000065", "문장 표현의 적절성", [a])
        assert weak_answer(a, "문장 표현의 적절성", st) == "모름", a
    assert not volume_answer_ok("잘 모르겠어요", 520, 800) and volume_answer_ok("280자요", 520, 800)


# ---------- 5차 참고(066 s_1c4357d1 #10): 수업 목표와 거꾸로 된 질문 ----------
def test_066_same_start_question_turned_into_change():
    from test_qa_1215 import _lesson_state
    st, _ = _lesson_state("sub_000065", "문장 표현의 적절성", [])
    t, _, note = apply_rules(st, "hunjang", "자네 글의 1번째 문장 \"휴대폰은 편리하다\"를 다시 보게. 같은 꼴로 시작하는 짧은 문장 하나를 더 써 보겠나?", [])
    assert t.endswith("이 문장을 다른 짜임으로 바꿔 써 보겠나?") and "더 써" not in t and note["same_start_fixed"]
    ok = "같은 꼴로 시작하는 문장 하나를 다른 짜임으로 바꿔 써 보겠나?"   # mock_policy 원래 질문은 그대로
    assert apply_rules(st, "hunjang", ok, [])[0].endswith(ok)
    st2, _ = _lesson_state("sub_000065", "설명의 구체성", [])
    assert "더 써" in apply_rules(st2, "hunjang", "같은 꼴로 시작하는 짧은 문장 하나를 더 써 보겠나?", [])[0]   # 다른 수업은 건드리지 않음


# ---------- N13(6차, sub_000067): 논제에 답한 글(관련 판정 '해당 아님')에 "다른 이야기를 했네" ----------
def test_n13_on_topic_low_reading_not_called_off_topic():
    from qa1214_util import eval_of
    from hunjang import tools as T
    ev = eval_of("sub_000067")
    assert ev["측정조건"]["논제관련보정"]["예확률"] == 1.0 and T.low_reading(ev)
    assert T.off_topic(ev) is False
    assert T.off_topic(eval_of("sub_000059")) is True           # 해당(논제와 어긋남)이면 그대로
    ev2 = json.loads(json.dumps(ev)); ev2["측정조건"].pop("논제관련보정")
    assert T.off_topic(ev2) is True                              # 판정 정보가 없으면 지금처럼 독해력 1점 이하


def test_n13_first_lesson_head():
    from test_qa_1214_content import open_session, texts
    rt, sid, r = open_session("sub_000067")
    first = texts(rt.message(sid, "네, 배우겠습니다"), "hunjang")[0]
    assert "논제가 묻는 것을 덜 짚었네" in first and "다른 이야기" not in first
    rt, sid, r = open_session("sub_000059")
    first = texts(rt.message(sid, "네, 배우겠습니다"), "hunjang")[0]
    assert "답하지 않고 다른 이야기를 했네" in first
