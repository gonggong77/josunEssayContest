"""학생이 [선택] 한 뒤의 '다음 할 일' 안내: diagnose(selected_items) 로 이끈다 (4비트 v4 골든 B G15~G19)."""
from hunjang.tools import next_hint

PLAN = {"mode": "choice", "needs_choice": True, "lessons": [], "candidates": []}


def st(*user):
    return {"phase": "choosing", "plan": PLAN, "messages": [{"role": "user", "content": u} for u in user]}


def test_after_choice_points_to_diagnose():
    h = next_hint(st("[알림] 시작", "[선택] 사고의 창의성"))
    assert 'diagnose(selected_items=["사고의 창의성"])' in h


def test_after_choice_many_and_none():
    assert '["문법의 정확성", "설명의 구체성"]' in next_hint(st("[선택] 문법의 정확성, 설명의 구체성"))
    assert "selected_items=[]" in next_hint(st("[선택] (없음)"))


def test_before_choice_unchanged():
    assert next_hint(st("[알림] 시작")).startswith("ask_student_choice")



# ---- 서버가 [선택] 항목을 diagnose 에 채우기 (G15 평가 JSON) ----
import json  # noqa: E402
from pathlib import Path  # noqa: E402

from hunjang import rubric  # noqa: E402
from hunjang.config import load_params  # noqa: E402
from hunjang.tools import t_ask_student_choice, t_diagnose  # noqa: E402

P = load_params()
G15 = next(c for c in json.loads((Path(__file__).parents[1] / "mlops/golden/golden_v0.json").read_text(encoding="utf-8"))["cases"]
           if c["id"] == "G15")


class RT:
    params = P


def choosing(*user):
    ev = G15["eval_json"]
    return {"phase": "choosing", "plan": rubric.diagnose(ev, P), "eval_json": ev,
            "messages": [{"role": "user", "content": u} for u in user]}


def test_diagnose_fills_choice_when_model_forgets():
    res, upd, _ = t_diagnose({"score": {"아무": "값"}}, choosing("[알림] 시작", "[선택] 사고의 창의성"), RT)
    assert res["selected_items_filled"] == ["사고의 창의성"]
    assert upd["plan"]["needs_choice"] is False and upd["phase"] == "lesson"
    assert [l["items"] for l in upd["plan"]["lessons"]] == [["사고의 창의성"]]


def test_diagnose_model_given_choice_untouched():
    res, upd, _ = t_diagnose({"selected_items": ["사고의 창의성"]}, choosing("[선택] 사고의 창의성"), RT)
    assert "selected_items_filled" not in res and upd["plan"]["needs_choice"] is False


def test_diagnose_before_choice_not_filled():
    st = choosing("[알림] 시작")
    st["plan"] = None
    res, upd, _ = t_diagnose({}, st, RT)
    assert "selected_items_filled" not in res and upd["plan"]["needs_choice"] is True


def test_empty_choice_hint_and_no_reask():
    st = choosing("[선택] (없음)")
    assert "아무 항목도 고르지 않았다" in next_hint(st)
    res, _, yielded = t_ask_student_choice({}, st, RT)
    assert "이미" in res["error"] and yielded is False


# ---- 항목 이름을 수업 번호로 ----
from hunjang.tools import run_tool  # noqa: E402


def lesson_state():
    ev = G15["eval_json"]
    plan = rubric.diagnose(ev, P, selected_items=["사고의 창의성"])
    for l in plan["lessons"]:
        l["status"] = "pending"
    return {"phase": "lesson", "persona": "hunjang", "plan": plan, "eval_json": ev, "messages": [], "active_lesson": None}


def test_item_name_maps_to_lesson_id():
    st = lesson_state()
    lid = st["plan"]["lessons"][0]["lesson_id"]
    res, upd, _ = run_tool("teach_content", {"lesson_id": "사고의 창의성"}, st, RT)
    assert "error" not in res and res["lesson_id"] == lid and res["lesson_id_filled"] == lid
    assert upd["active_lesson"] == lid


def test_real_id_and_unknown_untouched():
    st = lesson_state()
    lid = st["plan"]["lessons"][0]["lesson_id"]
    res, _, _ = run_tool("teach_content", {"lesson_id": lid}, st, RT)
    assert "lesson_id_filled" not in res
    res, _, _ = run_tool("teach_content", {"lesson_id": "없는 항목"}, st, RT)
    assert "error" in res and "lesson_id_filled" not in res
