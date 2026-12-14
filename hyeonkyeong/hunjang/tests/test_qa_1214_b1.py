"""B1(12/14 앱 QA L01-a, sub_000034): 표현 스승 첫 과제에 학생이 '글쿤요'만 했는데 수업이 끝나고,
훈장님이 '끝까지 붙들었구먼'이라고 사실과 다른 칭찬을 했다. 고쳐 쓴 문장을 한 번도 내지 않았으면 수업을 끝내지 않는다."""
import re

from qa1214_util import call, last_user, open_session, texts

from hunjang import tools

# 앱 시험에서 실제 모델(hunjang-lora)이 '글쿤요'에 한 말 그대로
B1_SAY = "아직 '찾을수'를 바르게 고쳐 쓰지 못했구려. 그 자리에 들어갈 말은 '찾을 수'이오. 이 점을 꼭 기억하시구려."


def gives_up(h, persona):
    return persona == "expression" and last_user(h) in ("글쿤요", "네", "아하")


RULES = [(gives_up, {"content": B1_SAY, "tool_calls": [call("complete_lesson", lesson_id="L1", summary="고쳐 쓰기를 어려워해 바른 꼴을 짚어 주고 마침")]})]


def _to_expression():
    rt, sid, r = open_session("sub_000034", RULES)
    r = rt.message(sid, "네, 배우겠습니다")
    assert r["persona"] == "expression" and rt._state(sid)["active_lesson"] == "L1"
    return rt, sid, r


def test_back_channel_does_not_end_expression_lesson():
    rt, sid, r0 = _to_expression()
    shown = re.findall(r'"([^"]{4,})"', texts(r0, "expression")[-1])[-1]   # 표현 스승이 고쳐 쓰라고 보인 문장
    r = rt.message(sid, "글쿤요")
    st = rt._state(sid)
    assert st["active_lesson"] == "L1" and not st["done_lessons"]          # 수업이 끝나지 않았다
    assert r["persona"] == "expression"
    said = " ".join(texts(r))
    assert all(m["speaker"] == "expression" for m in r["messages"] if m["speaker"] != "student")   # 훈장님이 나오지 않는다
    assert "끝까지 붙들었" not in said and "잘 해냈" not in said
    assert "다시 써 보시구려" in said and f'"{shown}"' in said             # 같은 문장을 다시 내 준다
    m = [x for x in st["messages"] if x.get("complete_refused")]
    assert m and m[-1]["model_said"] == B1_SAY                             # 모델 말은 기록으로만 남긴다


def test_lesson_ends_after_real_rewrite():
    rt, sid, _ = _to_expression()
    rt.message(sid, "글쿤요")
    rt.message(sid, "첫째, 스마트폰은 수업에서 바로 자료를 찾을 수 있게 해 준다.")
    st = rt._state(sid)
    assert [d["lesson_id"] for d in st["done_lessons"]] == ["L1"]


def test_three_non_answers_may_end():
    """고쳐 쓰지 못하고 세 번 답했으면(힌트 다 줌) 바른 꼴을 보여 주고 끝낼 수 있다(끝없이 붙잡지 않는다)."""
    rt, sid, _ = _to_expression()
    for a in ("글쿤요", "네"):
        rt.message(sid, a)
    r = rt.message(sid, "아하")
    st = rt._state(sid)
    assert [d["lesson_id"] for d in st["done_lessons"]] == ["L1"] and st["done_lessons"][0]["rewrote"] is False
    expr, hun = texts(r, "expression"), " ".join(texts(r, "hunjang"))
    assert "고쳐 쓰지 못했" in expr[-1] and "찾을 수" in expr[-1]          # 고쳐 쓰지 못한 사실과 바른 꼴을 말한다
    assert "끝까지 붙들었" not in hun and "잘 해냈" not in hun              # 사실과 다른 칭찬이 없다
    assert "고쳐 쓰기까지 가지 못했구먼" in hun


def test_three_non_answers_mock_teacher_gets_right_form():
    """목업 표현 스승('바른 꼴은 위에 보여 준 그대로이니')처럼 바른 꼴을 말하지 않고 끝내면 서버가 붙인다."""
    rt, sid, _ = open_session("sub_000034")
    rt.message(sid, "네, 배우겠습니다")
    for a in ("모르겠어요", "잘 모르겠어요"):
        rt.message(sid, a)
    r = rt.message(sid, "어려워요 모르겠어요")
    expr, hun = texts(r, "expression"), " ".join(texts(r, "hunjang"))
    assert rt._state(sid)["done_lessons"] and "→" in expr[-1] and "끝까지 붙들었" not in hun


def test_tool_refuses_without_rewrite():
    rt, sid, _ = _to_expression()
    st = dict(rt._state(sid))
    st["messages"] = st["messages"] + [{"role": "user", "content": "글쿤요"}]
    res, upd, _ = tools.run_tool("complete_lesson", {"lesson_id": "L1"}, dict(st, persona="expression"), rt)
    assert "error" in res and "고쳐 쓴 문장" in res["error"] and not upd
