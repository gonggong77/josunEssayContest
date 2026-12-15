"""12/14 앱 QA L03·L07(sub_000039: 논제는 '학교가 … 전기 절약을 강제해도 되는가?', 글은 과학 기술 일반론).
Q3 질문에 대상 문장을 인용, Q4 약한 답을 통과시키지 않음·논제 어긋남을 첫 수업에서 짚음, B5 되묻기, B4 도식 실패 문구, Q7 수업 상한."""
import json

from qa1214_util import P, call, eval_of, last_user, open_session, texts

from hunjang import diagram_key, rubric, tools
from hunjang.graph import apply_rules

EV = eval_of("sub_000039")
NO_CAP = dict(P, 진단=dict(P["진단"], 필수_수업_최대수=0))

# 앱 시험에서 실제 모델이 한 말
VAGUE_Q = ("'문장 표현의 적절성' 점수는 '중'일세. 이 항목은 '문장 구조가 다양하고 문장 길이가 알맞은가'를 본다네. "
           "같은 꼴로 시작하는 문장 하나를 다른 짜임으로 바꿔 써 보겠나?")
KEY_FAIL = "자네 글을 도식으로 옮겨 둘 수 없구먼. 그럼 이 항목은 패스하고 다음 '글 구조의 완결성'부터 보세."


def just_got(name):
    """바로 앞이 도구 name 의 결과이고 이번 차례에 아직 말하지 않았다."""
    def when(h, persona):
        return persona == "hunjang" and h and h[-1]["role"] == "tool" and h[-1].get("name") == name
    return when


def _lesson_state(item, *answers):
    """item 수업(L1, 훈장님)이 진행 중이고 학생이 answers 를 말한 상태."""
    plan = {"mode": "required", "announced": True, "lessons": [{"lesson_id": "L1", "teacher": "hunjang", "items": [item], "status": "active"}]}
    msgs = [{"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "teach_content", "arguments": {"lesson_id": "L1"}}]},
            {"role": "tool", "name": "teach_content", "tool_call_id": "c1", "content": "{}"},
            {"role": "assistant", "content": "질문일세?", "tool_calls": []}]
    for a in answers:
        msgs += [{"role": "user", "content": a}, {"role": "assistant", "content": "음.", "tool_calls": []}]
    return {"eval_json": EV, "plan": plan, "active_lesson": "L1", "persona": "hunjang", "phase": "lesson", "messages": msgs[:-1]}


# ---------------- Q3: 질문에 대상 문장을 인용 ----------------
def test_q3_vague_question_gets_target_sentence():
    rt, sid, r = open_session("sub_000039", [(just_got("teach_content"), {"content": VAGUE_Q})])
    r = rt.message(sid, "네, 배우겠습니다")
    q = texts(r)[-1]
    assert "4번째 문장 '기술은 좋은 것이다'를 다시 보게" in q            # 평가 근거 문장(약한 판정 먼저, 없으면 첫 근거)
    assert "이 문장을 다른 짜임으로 바꿔 써 보겠나?" in q and "같은 꼴로 시작하는 문장 하나를" not in q
    st = rt._state(sid)
    tc = next(json.loads(m["content"]) for m in st["messages"] if m["role"] == "tool" and m["name"] == "teach_content")
    assert tc["짚을_문장"] == {"i": 4, "text": "기술은 좋은 것이다."}


def test_q3_already_quoted_is_left_alone():
    from hunjang.fill import fill_target
    t = "자네 글의 12번째 문장 '신기했다'를 보게. 무엇이 신기했는지 말해 보겠나?"
    assert fill_target(t, "자네 글의 4번째 문장 '기술은 좋은 것이다'를 다시 보게.", [(i, x) for i, x in [(12, "신기했다.")]]) == (t, False)


def test_fill_target_topic_clause_not_doubled():
    """짚을 말이 논제 문장이고 모델이 이미 그 말을 했으면 또 붙이지 않는다(12/15 연기 시험)."""
    from hunjang.fill import fill_target
    clause = "논제는 '기술은 사람을 행복하게 하는가' 하고 물었네."
    t = clause + " 이 문제를 남들과 다르게 본다면 어떻게 보겠나?"
    assert fill_target(t, clause, [(1, "기술은 편리하다.")]) == (t, False)
    out, put = fill_target("이 문제를 남들과 다르게 본다면 어떻게 보겠나?", clause, [(1, "기술은 편리하다.")])
    assert put and out.count(clause) == 1


# ---------------- Q4: 논제와 어긋난 글을 첫 수업에서 짚고, 약한 답을 통과시키지 않는다 ----------------
def test_q4_off_topic_said_at_first_lesson():
    rt, sid, r = open_session("sub_000039")
    r = rt.message(sid, "네, 배우겠습니다")
    first = texts(r, "hunjang")[0]
    assert "논제는 '학교가 가정에서 버려지는 전등을 끄는 캠페인처럼 전기 절약을 강제해도 되는가?' 하고 물었는데" in first
    assert "답하지 않고 다른 이야기를 했네" in first
    r = rt.message(sid, "\"기술은 좋은 것이다\"를 \"기술은 우리 삶을 편리하게 해 주므로 좋은 것이다\"로 바꿨어요.")
    assert not any("답하지 않고 다른 이야기를" in t for t in texts(r))   # 한 번만 말한다


def test_q4_weak_answers():
    w = lambda item, *a: tools.completion_block(_lesson_state(item, *a), "L1")  # noqa: E731
    # L07: 논제와 어긋난 글인데 '주제는 과학 기술이 좋다'를 통과시켰다
    b = w("주제의 명료성", "주제는 과학 기술이 좋다는 거예요. 화산 실험 이야기가 주제랑 멀어요.")
    assert b["reason"] == "학생 답이 약함(논제와 어긋남)" and "전기 절약을 강제해도 되는가?" in b["say"]
    # L07: '신기했다' + '그래서' + '로봇이 나올 것' — 짚은 문장(4·10번)과 먼 문장
    b = w("구조의 일관성", "\"신기했다\"와 \"앞으로는 더 많은 로봇이 나올 것이다\" 사이에 \"그래서\"를 넣으면 될 것 같아요.")
    assert b["reason"] == "학생 답이 약함(다른 문장)" and "4번째 문장 '기술은 좋은 것이다'를" in b["say"]
    assert w("구조의 일관성", "음 잘 모르겠어요")["reason"] == "학생 답이 약함(모름)"
    assert w("구조의 일관성", "\"기술은 좋은 것이다\" 앞에 \"그래서\"를 넣을게요.") is None
    # 학생이 잘못을 스스로 짚은 좋은 답은 통과
    assert w("프롬프트 독해력", "논제는 학교가 전기 절약을 강제해도 되냐는 건데 제 글은 과학 기술 이야기만 했어요.") is None
    assert w("주제의 명료성", "학교가 전기 절약을 강제하면 안 된다는 것이 제 주제예요.") is None
    # 세 번 답한 뒤에는 끝낼 수 있다(끝없이 붙잡지 않는다)
    assert w("주제의 명료성", "과학이요", "과학 기술이요", "과학 기술이 좋다는 거예요") is None
    # 아직 답하지 않았으면 끝내지 않는다
    assert w("설명의 구체성")["reason"] == "학생이 아직 답하지 않음"


def test_q4_praise_on_weak_answer_is_replaced():
    """모델이 '몰라요'에도 '바로 그것일세!'하며 끝내려 하면 서버가 끝내기를 빼고 문장을 짚어 다시 묻는다."""
    praise = {"content": "자네가 말한 '몰라요', 바로 그것일세! 그렇게 글에 보태면 훨씬 단단해지겠네. 이 공부는 여기까지 하세.",
              "tool_calls": [call("complete_lesson", lesson_id="L1", summary="바로 스스로 답함")]}
    rt, sid, _ = open_session("sub_000039", [(lambda h, p: p == "hunjang" and last_user(h) == "몰라요", praise)])
    rt.message(sid, "네, 배우겠습니다")
    r = rt.message(sid, "몰라요")
    said = " ".join(texts(r))
    assert "바로 그것일세" not in said and "4번째 문장 '기술은 좋은 것이다'를" in said
    st = rt._state(sid)
    assert st["active_lesson"] == "L1" and not st["done_lessons"]


# ---------------- B5: 되묻기는 딴소리가 아니다 ----------------
def test_b5_which_sentence_reply_points_sentence():
    rt, sid, _ = open_session("sub_000039")
    rt.message(sid, "네, 배우겠습니다")
    n = len(rt.llm.calls)
    r = rt.message(sid, "어떤 문장이요?")
    said = " ".join(texts(r))
    assert "거리가 있네" not in said and "4번째 문장 '기술은 좋은 것이다'를" in said and "?" in said
    assert len(rt.llm.calls) == n                      # 모델을 부르지 않고 서버가 답한다
    assert tools.is_clarify("어느 부분이요??") and tools.is_clarify("무슨 뜻이에요?") and tools.is_clarify("어디요?")
    assert not tools.is_clarify("훈장님 오늘 점심 뭐 드셨어요? ㅋㅋ") and not tools.is_clarify("몰라요")


# ---------------- B4: 도식 정답지 실패 뒤 문구 ----------------
def test_b4_key_fail_message(monkeypatch):
    rt, sid, _ = open_session("sub_000039", [(just_got("make_diagram_answer_key"), {"content": KEY_FAIL,
                                                                                   "tool_calls": [call("teach_content", lesson_id="L2")]})])

    def fail(topic, sents):
        raise diagram_key.DiagramKeyGenError("판정 불가", [], {})
    monkeypatch.setattr(rt, "make_answer_key", fail)
    rt.message(sid, "네, 배우겠습니다")
    r = rt.message(sid, "\"기술은 좋은 것이다\"를 \"기술은 우리 삶을 편리하게 해 주므로 좋은 것이다\"로 바꿨어요.")
    said = " ".join(texts(r))
    assert "패스" not in said and "다음 '글 구조의 완결성'부터" not in said
    assert "그럼 '글 구조의 완결성'은 내가 직접 보겠네." in said
    assert rt._state(sid)["active_lesson"] == "L2"      # 훈장님이 직접 수업을 이어 간다


# ---------------- Q7: 필수 수업은 4개까지, 나머지는 다음 서당으로 ----------------
def test_q7_cap_and_announce():
    d = rubric.diagnose(EV, P)
    items = [i for l in d["lessons"] for i in l["items"]]
    assert len(d["lessons"]) == 4 and "프롬프트 독해력" in items and "분량의 적절성" in items
    assert d["deferred"] == ["구조의 일관성", "주제의 명료성", "설명의 구체성", "사고의 창의성"]
    assert len(rubric.diagnose(EV, NO_CAP)["lessons"]) == 8           # 0이면 상한 없음(예전처럼)
    rt, sid, r = open_session("sub_000039")
    ann = texts(r)[-1]
    assert "다음 서당에서 이어 보세." in ann and ann.endswith("?") and "'구조의 일관성', '주제의 명료성', '설명의 구체성', '사고의 창의성'은" in ann


def test_q8_no_lesson_no_learned():
    st = {"messages": [], "done_lessons": [], "eval_json": EV, "plan": {"mode": "choice"}}
    t, _, _ = apply_rules(st, "hunjang", "그래, 고르지 않아도 괜찮네. 배운 것을 살려 자네 글을 한번 고쳐 보면 어떻겠나?", [])
    assert "배운 것을" not in t and "평가에서 짚은 곳을 살펴 자네 글을" in t
