"""6유형 도식 정답지(검증·생성)와 구성 스승 수업."""
import json

import pytest

from hunjang import config, diagram_key, structure_teacher
from hunjang import diagram_templates as dt

SENTS = [(1, "학교에서 숙제를 없애야 할까?"), (2, "나는 숙제를 줄여야 한다고 생각한다."), (3, "숙제가 많으면 쉬는 시간이 사라진다."),
         (4, "어떤 사람들은 숙제가 복습에 도움이 된다고 한다."), (5, "하지만 복습은 수업 시간에도 할수 있다."), (6, "따라서 숙제는 줄여야 한다.")]


def N(id, role, text="", to=(), missing=False, s=(1,), tag=""):
    return {"id": id, "role": role, "text": text, "missing": missing, "sentences": [] if missing else list(s), "to": list(to), "tag": tag}


def problem_key():
    return {"type": "problem_solving", "type_reason": "문제와 방안이 중심", "relation": "해당 없음", "outside": [],
            "nodes": [N("n1", "problem", "장애인에 대한 부정적 인식"), N("n2", "severity", "차별이 없다는 응답이 낮음", ["n1"]),
                      N("n3", "cause", "접촉 결여로 인한 편견"), N("n4", "cause", "정책 부재"),
                      N("n5", "solution", "상호 접촉 기회 늘리기", ["n3"]), N("n6", "solution", "관련 법 강화", ["n4"]),
                      N("n7", "solution_basis", "직접 만나면 가치관이 바뀜", ["n5"]), N("n8", "conclusion", missing=True)]}


def test_valid_keys_for_each_type():
    keys = {
        "problem_solving": problem_key(),
        "argument": diagram_key.mock_raw_key(SENTS),
        "rebuttal": {"type": "rebuttal", "type_reason": "특정 제도의 한계 지적", "relation": "해당 없음", "outside": [],
                     "nodes": [N("n1", "claim_target", "모두에게 같은 교육 제도"),
                               N("n2", "rebuttal", "출발점이 달라 앞선 사람이 이김", ["n1"], tag="한계"),
                               N("n3", "rebuttal", "재정 부담으로 약자 지원이 어려워짐", ["n1"], tag="한계"),
                               N("n4", "stance", "필요한 만큼 주는 것이 평등")]},
        "compare": {"type": "compare", "type_reason": "두 대상 비교", "relation": "해당 없음", "outside": [],
                    "nodes": [N("a", "subject_a", "민속놀이"), N("b", "subject_b", "오늘날 게임"), N("c1", "criterion", "함께 노는가"),
                              N("x1", "a_side", "다같이 교감", ["c1"]), N("x2", "b_side", "혼자 하기 쉬움", ["c1"]),
                              N("x3", "verdict", "함께함의 정도가 다름", ["c1"], tag="차이점"), N("z", "synthesis", missing=True)]},
        "cause_effect": {"type": "cause_effect", "type_reason": "원인 분석 중심", "relation": "해당 없음", "outside": [],
                         "nodes": [N("p", "phenomenon", "젠더갈등 심화"), N("c1", "cause", "페미니즘의 정치적 이용", ["p"]),
                                   N("c2", "cause", "할당제에 대한 분노", ["c1"]), N("e1", "effect", "서로 혐오", ["p"], tag="부정"),
                                   N("k", "conclusion", "혐오는 사라져야 함")]},
        "summary": {"type": "summary", "type_reason": "사례 소개", "relation": "병렬", "outside": [],
                    "nodes": [N("t", "target", "커뮤니티 스토어"), N("m", "main", "장애 인식 개선 매장"),
                              N("f1", "feature", "장애인 고용률 50%", ["m"]), N("d1", "detail", "14명 중 7명", ["f1"]),
                              N("s", "synthesis", missing=True)]},
    }
    for typ, raw in keys.items():
        k = dt.validate_answer_key(raw, n_sentences=6)
        assert k["type"] == typ and k["version"] == dt.VERSION
        structure_teacher.start_lesson(k, seed=1)   # 구성 스승이 받는다


@pytest.mark.parametrize("mutate, needle", [
    (lambda k: k["nodes"][2].update(missing=True, text=""), "(답안에 없음) 칸으로는"),   # n5 해결 방안 → n3 원인(없음)
    (lambda k: k["nodes"][1].update(to=[]), "이어진 칸이 1개"),
    (lambda k: k["nodes"].append(N("n9", "stance", "아무거나")), "없는 칸"),
    (lambda k: k["nodes"][3].update(text="접촉 결여로 인한 편견"), "글귀가 겹친다"),
    (lambda k: k["nodes"][4].update(to=["n2"]), "허용되지 않는 연결"),
    (lambda k: k["nodes"].pop(0), "'문제 상황'(problem) 칸이 1개 이상"),
    (lambda k: k["nodes"][1].update(missing=True, text=""), "(답안에 없음)으로 둘 수 없다"),
    (lambda k: k["nodes"][2].update(sentences=[99]), "없는 문장 번호"),
])
def test_invalid_keys_are_rejected(mutate, needle):
    raw = problem_key()
    mutate(raw)
    with pytest.raises(dt.AnswerKeyError) as e:
        dt.validate_answer_key(raw, n_sentences=6)
    assert any(needle in p for p in e.value.problems), e.value.problems


def test_undecidable_key_cannot_start_lesson():
    k = dt.validate_answer_key({"type": "undecidable", "type_reason": "주제와 무관", "relation": "해당 없음", "nodes": [],
                                "outside": [{"text": "인물 이야기", "sentences": [1]}]})
    with pytest.raises(dt.AnswerKeyError):
        structure_teacher.start_lesson(k)


def _solve(s, key):
    given = {p["pid"] for p in s.view()["pieces"]}
    pid_of = {i: i for i in given}
    for n in key["nodes"]:
        if n["missing"] or n["id"] in given:
            continue
        pid = s.place_slot(n["role"])
        s.put_text(pid, n["text"])
        pid_of[n["id"]] = pid
    for e in key["edges"]:
        if e["from"] in pid_of and e["to"] in pid_of:
            s.connect(pid_of[e["from"]], pid_of[e["to"]])


def test_lesson_perfect_solve_and_missing_note():
    key = dt.validate_answer_key(problem_key(), n_sentences=6)
    s = structure_teacher.start_lesson(key, seed=3)
    v = s.view()
    assert v["type_label"] == "문제 해결형" and [p["pid"] for p in v["pieces"]] == ["n1"]   # 문제 상황만 주어진다
    assert v["missing"] == [{"role": "conclusion", "role_label": "결론"}] and "자네 글에 없는 자리" in v["instruction"]
    assert set(v["options"]) == {n["text"] for n in key["nodes"] if not n["missing"]} - {"장애인에 대한 부정적 인식"}
    with pytest.raises(structure_teacher.LessonError):
        s.connect(s.place_slot("solution"), "n1")        # 해결 방안은 문제 상황에 이을 수 없다(템플릿 규칙)
    s.remove_piece("stu1")
    _solve(s, key)
    out = s.submit()
    assert out["ended"] and out["result"].ending == "perfect" and out["result"].missing_roles == ["결론"]
    assert "결론" in out["result"].message


def test_lesson_hints_keep_correct_pieces_and_end_at_4():
    key = dt.validate_answer_key(problem_key(), n_sentences=6)
    s = structure_teacher.start_lesson(key, seed=5)
    good = s.place_slot("cause")
    s.put_text(good, "정책 부재")
    bad = s.place_slot("solution")
    s.put_text(bad, "직접 만나면 가치관이 바뀜")              # 칸 종류가 틀림 → 힌트로 넘어가면 지워진다
    assert s.submit()["correct"] is False
    s.give_up()
    texts = {p["text"] for p in s.view()["pieces"]}
    assert "정책 부재" in texts and "직접 만나면 가치관이 바뀜" not in texts
    s.give_up()
    assert len(s.view()["pieces"]) == 7 and len(s.view()["edges"]) == 4   # 힌트2: 칸(답안에 없는 칸 빼고)과 이음이 모두 보인다
    with pytest.raises(structure_teacher.LessonError):
        s.place_slot("cause")
    s.give_up()
    out = s.give_up()
    assert out["ended"] and out["result"].solved_by_student is False and out["result"].hints_used == 4


class FakeMaker:
    """Claude 대신: 처음엔 규칙에 어긋난 정답지, 다음엔 맞는 정답지."""
    name = "claude"

    def __init__(self, answers):
        self.answers, self.calls = list(answers), []

    def ask(self, system, messages):
        self.calls.append((system, [m["role"] for m in messages], messages[-1]["content"]))
        text = self.answers.pop(0)
        return text, [{"type": "text", "text": text}], {"model": "fake", "stop_reason": "end_turn", "usage": {}}


def test_claude_path_retries_with_problems():
    bad = problem_key()
    bad["nodes"][2].update(missing=True, text="")
    params = config.load_params()
    maker = FakeMaker([json.dumps(bad, ensure_ascii=False), json.dumps(problem_key(), ensure_ascii=False)])
    key, meta = diagram_key.make_answer_key("장애 인식 개선 방안", SENTS, params, maker=maker)
    assert key["type"] == "problem_solving" and meta["tries"] == 2
    system, roles, last = maker.calls[1]
    assert roles == ["user", "assistant", "user"] and "(답안에 없음) 칸으로는" in last
    assert "주장·논증형 (type: argument)" in system and "{TEMPLATES}" not in system   # 템플릿 규칙이 프롬프트에 들어갔다
    assert "[1] 학교에서 숙제를 없애야 할까?" in maker.calls[0][2]            # 답안은 문장 번호와 함께 간다


def test_claude_path_gives_up_after_max_tries():
    params = config.load_params()
    maker = FakeMaker(["{not json"] * 5)
    with pytest.raises(diagram_key.DiagramKeyGenError) as e:
        diagram_key.make_answer_key("논제", SENTS, params, maker=maker)
    assert e.value.meta["tries"] == params["도식정답지"]["최대시도"]


def test_schema_roles_cover_templates():
    sch = dt.response_schema()
    roles = set(sch["properties"]["nodes"]["items"]["properties"]["role"]["enum"])
    assert roles == {r for t in dt.TEMPLATES.values() for r in t["roles"]}
