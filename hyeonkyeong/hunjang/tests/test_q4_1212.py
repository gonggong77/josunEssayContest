"""v5 4비트 골든 B 남은 실패 대응(12/12): 계획 알리기·계획 세우기를 건너뛴 수업 도구, 검사 오탐, HF 템플릿 입력."""
import json
from pathlib import Path

from golden_runner import CASUAL, QUOTE_RE
from hunjang import rubric
from hunjang.config import load_params
from hunjang.llm import hf_messages, parse_prompted
from hunjang.tools import run_tool

P = load_params()
CASES = {c["id"]: c for c in json.loads((Path(__file__).parents[1] / "mlops/golden/golden_v0.json").read_text(encoding="utf-8"))["cases"]}


class RT:
    params = P
    lessons = {}


def state(cid, plan, *user, **kw):
    ev = CASES[cid]["eval_json"]
    return dict({"persona": "hunjang", "plan": plan, "eval_json": ev, "session_id": "s_test",
                 "messages": [{"role": "user", "content": u} for u in user]}, **kw)


def test_lesson_tool_before_announce_shows_plan():   # G08·G13·G14
    ev = CASES["G08"]["eval_json"]
    plan = rubric.diagnose(ev, P)
    res, upd, wait = run_tool("teach_content", {"lesson_id": "L1"}, state("G08", plan, "[알림] 시작"), RT)
    assert res["announce_filled"] == "teach_content" and wait
    assert upd["plan"]["announced"] and upd["ui"]["mode"] == "confirm_start"


def test_lesson_tool_after_choice_without_diagnose():   # G18
    ev = CASES["G15"]["eval_json"]
    s = state("G15", rubric.diagnose(ev, P), "[선택] 사고의 창의성", phase="choosing")
    res, upd, _ = run_tool("teach_content", {"lesson_id": "사고의 창의성"}, s, RT)
    assert res["plan_filled"] == ["L1"] and res["lesson_id_filled"] == "L1" and "error" not in res
    assert upd["active_lesson"] == "L1" and upd["plan"]["needs_choice"] is False


def test_casual_check_sentence_end_only():   # G20: '없어 처음' 같은 이음꼴은 말투 섞임이 아니다
    assert not CASUAL.search(QUOTE_RE.sub("", "자네 글에는 '답안 제출 이력'이 없어 처음 보는구먼."))
    assert not CASUAL.search(QUOTE_RE.sub("", "자네가 말한 ‘제 글에 예를 더 넣겠습니다’, 바로 그것일세!"))
    assert CASUAL.search("이 부분을 고쳐 보세요.") and CASUAL.search("그건 없어\n다음")


def test_hf_messages_match_training_shape():
    msgs = hf_messages([{"role": "system", "content": "s"},
                        {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "name": "diagnose", "arguments": {}}]},
                        {"role": "tool", "content": "{}", "tool_call_id": "c1", "name": "diagnose"}])
    assert msgs[1] == {"role": "assistant", "content": "", "tool_calls": [{"type": "function", "function": {"name": "diagnose", "arguments": {}}}]}
    assert msgs[2] == {"role": "tool", "name": "diagnose", "content": "{}"}
    out = parse_prompted('계획을 세우겠네.\n<tool_call>\n{"name": "announce_plan", "arguments": {}}\n</tool_call>')
    assert out["content"] == "계획을 세우겠네." and out["tool_calls"][0]["name"] == "announce_plan"
