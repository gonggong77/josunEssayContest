"""목업 모델로 골든셋 24건을 끝까지 돌려 자동 체크 6종을 모두 통과하는지, 그리고 체크가 잘못된 행동을 실제로 잡는지."""
import json

import pytest

from golden_runner import check_case, run_case, tone_score
from hunjang import config, mock_policy
from hunjang.service import Runtime

P = config.load_params(overrides={"모델.backend": "mock"})
CASES = json.load(open(config.ROOT / P["추적"]["골든셋"], encoding="utf-8"))["cases"]


@pytest.fixture(scope="module")
def rt():
    return Runtime(P, db_path=":memory:")


@pytest.mark.parametrize("case", CASES, ids=[c["id"] + "_" + c["name"] for c in CASES])
def test_golden_case_passes(rt, case):
    run = run_case(rt, case)
    assert run["error"] is None
    res = check_case(case, run)
    fails = {k: v for k, v in res.items() if v["pass"] is False}
    assert not fails, fails
    assert tone_score(run["state"]) >= 3.5


def test_checks_catch_wrong_teacher(monkeypatch):
    """표현 수업을 훈장님이 직접 하려는 잘못된 모델이면 스승 연결·진단 체크가 실패해야 한다."""
    real = mock_policy._hunjang

    def bad(history):
        out = real(history)
        for c in out.get("tool_calls", []):
            if c["name"] == "call_expression_teacher":
                c["name"] = "teach_content"
        return out

    monkeypatch.setattr(mock_policy, "_hunjang", bad)
    rt2 = Runtime(P, db_path=":memory:")
    case = next(c for c in CASES if c["name"] == "문법만_부족")
    res = check_case(case, run_case(rt2, case, max_turns=6))
    assert res["스승_연결"]["pass"] is False
    assert res["진단_정확도"]["pass"] is False


def test_checks_catch_invented_spelling(monkeypatch):
    """표현 스승이 맞춤법 도구에 없는 교정을 지어내면 맞춤법 일치 체크가 실패해야 한다."""
    real = mock_policy._explain

    def lie(item, look, res, essay):
        return "고칠 곳이오.\n- 「학교」→「핵교」: 지어낸 교정\n그럼 고쳐 써 보시구려: \"학교에 간다.\""

    monkeypatch.setattr(mock_policy, "_explain", lie)
    rt2 = Runtime(P, db_path=":memory:")
    case = next(c for c in CASES if c["id"] == "G28")   # 맞춤법 오류가 잡히는 글(오류가 없으면 설명 없이 마친다)
    res = check_case(case, run_case(rt2, case))
    assert res["맞춤법_일치"]["pass"] is False
