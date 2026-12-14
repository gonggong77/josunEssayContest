from hunjang.fill import fill_quotes

S = [(1, "요즘 동물원이 많다."), (2, "동물원은 동물을 구경하는 곳일 뿐 아니라, 멸종 위기의 동물을 보호하는 곳이기도 하다.")]


def test_clipped_quote_becomes_full_sentence():
    out, ch = fill_quotes("2번째 문장 '동물원은 동물을 구경하는 곳일 뿐 아니라, 멸종 위기의…'을 다시 보게.", S)
    assert "'동물원은 동물을 구경하는 곳일 뿐 아니라, 멸종 위기의 동물을 보호하는 곳이기도 하다'을" in out and ch


def test_unclipped_or_ambiguous_quote_left_alone():
    assert fill_quotes("'구경하는 곳'은 좋네", S) == ("'구경하는 곳'은 좋네", [])
    assert fill_quotes("'동물원…'", S + [(3, "동물원은 크다.")])[1] == []


from hunjang.fill import fill  # noqa: E402

ALL = [{"번호": i, "origin": f"틀{i}", "revised": f"바{i}", "이유": f"까닭{i}"} for i in range(1, 6)]


def test_teacher_lists_three_but_student_sees_all():
    sp = {"text": "틀1 이다.", "target": "essay", "errors": ALL, "all_errors": ALL}
    out, _ = fill("고칠 곳을 찾았소.\n- [오류1]: 까닭1\n- [오류2]: 까닭2\n그럼 이 문장을 직접 바르게 고쳐 써 보시구려: [오류1 문장]", sp)
    lines = out.split("\n")
    assert lines[1:6] == [f"- 「틀{i}」→「바{i}」: 까닭{i}" for i in range(1, 6)] and lines[6].startswith("그럼 이 문장")


def test_single_hint_and_answer_check_not_extended():
    sp = {"text": "틀1 이다.", "target": "essay", "errors": ALL, "all_errors": ALL}
    assert "틀2" not in fill("그럼 이 한 곳만 보시오.\n- [오류1]: 까닭1", sp)[0]
    assert "틀2" not in fill("아깝소.\n- [오류1]: 까닭1", dict(sp, target="answer"))[0]
