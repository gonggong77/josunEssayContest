"""v5 다중 턴: 수업 메모가 다음 스승 프롬프트에 들어가는지, 다중 턴 체크가 v4식 행동(무조건 칭찬하고 끝냄)을 잡는지."""
import json

from golden_runner import check_case, run_case
from hunjang import config, mock_policy
from hunjang.graph import system_prompt
from hunjang.service import Runtime

P = config.load_params(overrides={"모델.backend": "mock"})
CASES = {c["id"]: c for c in json.load(open(config.ROOT / P["추적"]["골든셋"], encoding="utf-8"))["cases"]}


def _run(cid):
    rt = Runtime(P, db_path=":memory:")
    run = run_case(rt, CASES[cid])
    assert run["error"] is None
    return run, check_case(CASES[cid], run)


def test_memo_reaches_next_teacher():
    run, _ = _run("G29")
    st = run["state"]
    expr = st["done_lessons"][0]
    assert expr["teacher"] == "expression" and expr["student_turns"] == 2 and expr["left_errors"] == 0
    prompt = system_prompt("hunjang", st, P)
    assert "[앞 수업 메모]" in prompt and "학생 답 2번, 남은 오류 0개" in prompt


def test_expression_asks_again_when_errors_left():
    run, res = _run("G28")
    checks = [c for m in run["state"]["messages"] if m["role"] == "assistant" for c in m.get("tool_calls") or []
              if c["name"] == "spellcheck" and c["arguments"].get("target") == "answer"]
    assert len(checks) == 2 and all(v["pass"] is not False for v in res.values())


def test_checks_catch_v4_style(monkeypatch):
    """학생 답이 무엇이든 칭찬하고 고정 메모로 끝내는 v4식 훈장님이면 다중 턴 체크가 떨어져야 한다."""
    def v4(res, lid, answers):
        return mock_policy._say("좋은 생각일세! 이 공부는 여기까지 하세.",
                                mock_policy._call("complete_lesson", lesson_id=lid, summary="보완 방향을 스스로 말해 봄"))
    monkeypatch.setattr(mock_policy, "_content_reply", v4)
    _, res = _run("G27")
    assert res["힌트_단계"]["pass"] is False
    assert res["틀린답_바로잡기"]["pass"] is False
    assert res["메모_연계"]["pass"] is False
    _, res = _run("G26")
    assert res["답_이어받기"]["pass"] is False
