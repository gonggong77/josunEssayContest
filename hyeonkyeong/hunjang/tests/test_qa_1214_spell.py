"""12/14 앱 QA L01-b(sub_000040) 표현 스승 맞춤법.
C1: 바른 API가 '않된다고'→'안된다고'로 고쳐 주는데 바른 꼴은 '안 된다고'다(예외 목록으로 바로잡고 전한다).
C2: 고쳐 쓴 문장에 처음 짚은 '생각 한다'가 그대로 남았는데 바른 API가 놓쳐 통과했다(처음 짚은 오류를 따로 확인한다)."""
from qa1214_util import P, eval_of

from hunjang import korean_tools, tools

EV = eval_of("sub_000040")
# 앱 시험 때 바른 API가 낸 결과(글 전체 / 틀리게 고쳐 쓴 문장)
ESSAY_ERRS = [{"origin": "생각 한다.", "revised": "생각한다.", "이유": "'생각하다'는 사전에 한 낱말로 올라 있는 용언이라 붙여 씁니다."},
              {"origin": "않된다고", "revised": "안된다고", "이유": "'않된다고'는 소리 나는 대로 적은 표기라 본모양을 밝힌 사전 표기 '안된다고'로 적습니다."},
              {"origin": "몇일", "revised": "며칠", "이유": "'몇일'은 비표준 표기라 '며칠'로 적습니다."}]
ANSWER_ERRS = [{"origin": "지키는것이", "revised": "지키는 것이", "이유": "'지키는것이'를 '지키는 것이'로 바꾸시오."}]
WRONG_REWRITE = "하지만 사람의 창작을 지키는것이 더 중요하다고 생각 한다."


class RT:
    params = P
    lessons = {}


def _state(*user):
    plan = {"mode": "required", "announced": True, "lessons": [{"lesson_id": "L1", "teacher": "expression", "items": ["문법의 정확성"], "status": "active"}]}
    return {"eval_json": EV, "plan": plan, "active_lesson": "L1", "persona": "expression", "phase": "lesson",
            "messages": [{"role": "user", "content": u} for u in user]}


def _api(monkeypatch, errs_by_text):
    monkeypatch.setattr(korean_tools, "spellcheck", lambda text, mode="auto": {"errors": [dict(e) for e in errs_by_text(text)], "backend": "bareun(시험)"})


def test_c1_an_doenda_spaced(monkeypatch):
    _api(monkeypatch, lambda t: ESSAY_ERRS)
    res, upd, _ = tools.run_tool("spellcheck", {"target": "essay"}, _state(), RT)
    e = next(x for x in res["errors"] if x["origin"] == "않된다고")
    assert e["revised"] == "안 된다고" and e["api_revised"] == "안된다고" and "띄어 씁니다" in e["이유"]
    assert [x["revised"] for x in upd["spell_last"]["essay_errors"]][1] == "안 된다고"


def test_c1_rules():
    assert tools.fix_api_error({"origin": "않될까", "revised": "안될까"})["revised"] == "안 될까"
    assert tools.fix_api_error({"origin": "안 된다고", "revised": "안된다고"}) is None        # 맞게 쓴 것을 틀렸다고 한 것은 뺀다
    assert tools.fix_api_error({"origin": "않됬다", "revised": "안됐다"})["revised"] == "안 됐다"   # 함께 고친 곳은 살린다
    assert tools.fix_api_error({"origin": "몇일", "revised": "며칠"}) == {"origin": "몇일", "revised": "며칠"}


def test_c2_original_error_left_in_rewrite(monkeypatch):
    _api(monkeypatch, lambda t: ESSAY_ERRS if t != WRONG_REWRITE else ANSWER_ERRS)
    st = _state()
    _, upd, _ = tools.run_tool("spellcheck", {"target": "essay"}, st, RT)
    st = dict(st, **upd, messages=[{"role": "user", "content": WRONG_REWRITE}])
    res, upd, _ = tools.run_tool("spellcheck", {"target": "answer"}, st, RT)
    origins = [e["origin"] for e in res["errors"]]
    assert origins == ["지키는것이", "생각 한다."]                       # 바른 API가 놓친 '생각 한다'도 다시 짚는다
    assert res["errors"][1]["재검사"] and res["errors"][1]["번호"] == 2
    assert upd["spell_last"]["essay_errors"] == st["spell_last"]["essay_errors"]   # 글 전체 결과는 다음 재검사에도 남는다
    # 바르게 고치면 남은 것이 없다
    st2 = dict(st, **upd, messages=[{"role": "user", "content": "하지만 사람의 창작을 지키는 것이 더 중요하다고 생각한다."}])
    _api(monkeypatch, lambda t: [])
    res, _, _ = tools.run_tool("spellcheck", {"target": "answer"}, st2, RT)
    assert res["errors"] == []
