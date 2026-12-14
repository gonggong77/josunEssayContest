"""앱 시험(12/10)에서 나온 문제의 회귀 시험: 원문 그대로 검사, 기다리는 도구 뒤엔 말 멈춤, 분량은 짧은 훈수."""
from hunjang import config, tools
from hunjang.service import Runtime

P = config.load_params(overrides={"모델.backend": "mock"})


def _state(text, msgs=()):
    ev = {"답안": {"text": text, "문장": [{"i": 1, "text": text}]}, "항목": []}
    return {"eval_json": ev, "messages": list(msgs), "persona": "expression"}


def test_spellcheck_reads_stored_essay_not_model_copy():
    rt = Runtime(P, db_path=":memory:")
    st = _state("나는 그 책을 본적이 있다.")
    res, _, _ = tools.run_tool("spellcheck", {"target": "essay", "text": "할수 있다."}, st, rt)   # 모델이 옮겨 적은 글은 무시
    assert "error" not in res and not any("할수" in e["origin"] for e in res["errors"])
    st["messages"] = [{"role": "user", "content": "나는 그 책을 볼수 있다."}, {"role": "user", "content": "[알림] x"}]
    res, _, _ = tools.run_tool("spellcheck", {"target": "answer"}, st, rt)
    assert any(e["origin"].startswith("볼수") for e in res["errors"])
    st["messages"] = [{"role": "user", "content": "글쿤요"}]   # 고쳐 쓴 글이 아닌 맞장구는 검사하지 않는다(12/14 앱 시험)
    res, _, _ = tools.run_tool("spellcheck", {"target": "answer"}, st, rt)
    assert "고쳐 쓰지 않았다" in res["error"]


def test_waiting_tools_end_the_turn():
    rt = Runtime(P, db_path=":memory:")
    plan = {"mode": "required", "lessons": [{"lesson_id": "L1", "teacher": "hunjang", "items": ["분량의 적절성"], "status": "pending"}]}
    _, _, y = tools.run_tool("announce_plan", {}, {"plan": plan, "persona": "hunjang"}, rt)
    assert y


def test_volume_lesson_is_short_advice():
    rt = Runtime(P, db_path=":memory:")
    ev = {"답안": {"text": "짧은 글.", "문장": [{"i": 1, "text": "짧은 글."}]},
          "항목": [{"이름": "분량의 적절성", "영역": "구성", "score": 0, "measured": True, "글자수": 300, "제시분량": 800, "근거": []}]}
    plan = {"mode": "required", "announced": True,
            "lessons": [{"lesson_id": "L1", "teacher": "hunjang", "items": ["분량의 적절성"], "status": "pending"}]}
    st = {"eval_json": ev, "plan": plan, "persona": "hunjang", "phase": "lesson", "messages": []}
    res, upd, _ = tools.run_tool("teach_content", {"lesson_id": "L1"}, st, rt)
    assert res["판단"] == "제시 분량보다 짧았다" and "sentences" not in res
    assert res["질문"] == "그럼 800자에 맞추려면 몇 자쯤 더 써야 하겠나?"
    st.update(upd)
    assert "하나만 묻는다" in tools.next_hint(st)   # 12/14 Q6: 분량도 질문 하나를 하고 답을 들은 뒤에 끝낸다
