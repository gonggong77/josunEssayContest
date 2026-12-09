import copy
import json

import pytest

from hunjang import config, evaljson, rubric

P = config.load_params(overrides={"모델.backend": "mock"})
EV = json.load(open(config.EXAMPLE_EVAL, encoding="utf-8"))


def with_scores(**sc):
    ev = copy.deepcopy(EV)
    for it in ev["항목"]:
        it["score"] = sc.get(it["이름"].replace(" ", "_"), 3)
    return ev


def test_example_is_valid():
    assert evaljson.validate(EV) == []


def test_required_mode_from_example():
    d = rubric.diagnose(EV, P)
    assert d["mode"] == "required"
    assert [l["items"] for l in d["lessons"]] == [["문법의 정확성"], ["사고의 창의성"]]
    assert [l["teacher"] for l in d["lessons"]] == ["expression", "hunjang"]


def test_structure_items_merge_into_one_lesson():
    d = rubric.diagnose(with_scores(문단_내_구조의_적절성=1, 글_구조의_완결성=0, 문법의_정확성=1), P)
    assert [(l["teacher"], l["items"]) for l in d["lessons"]] == [
        ("expression", ["문법의 정확성"]), ("structure", ["문단 내 구조의 적절성", "글 구조의 완결성"])]


def test_choice_mode_and_selection():
    ev = with_scores(문장_표현의_적절성=2, 사고의_창의성=2)
    d = rubric.diagnose(ev, P)
    assert d["mode"] == "choice" and d["needs_choice"] and [c["item"] for c in d["candidates"]] == ["문장 표현의 적절성", "사고의 창의성"]
    d2 = rubric.diagnose(ev, P, selected_items=["사고의 창의성"])
    assert [l["items"] for l in d2["lessons"]] == [["사고의 창의성"]]
    assert rubric.diagnose(ev, P, selected_items=[])["lessons"] == []
    with pytest.raises(ValueError):
        rubric.diagnose(ev, P, selected_items=["문법의 정확성"])   # 3점 항목은 고를 수 없다


def test_perfect_and_unmeasured():
    assert rubric.diagnose(with_scores(), P)["mode"] == "perfect"
    ev = with_scores(문법의_정확성=0)
    ev["항목"][0]["measured"] = False
    assert rubric.diagnose(ev, P)["mode"] == "perfect"


def test_validate_catches_bad_json():
    ev = copy.deepcopy(EV)
    ev["항목"] = ev["항목"][1:]
    ev["항목"][0]["score"] = 5
    probs = evaljson.validate(ev)
    assert any("문법의 정확성" in p for p in probs) and any("0~3" in p for p in probs)
