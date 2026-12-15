"""12/15 화면 이름: 앱으로 내보낼 때만 표현 스승→주시경 선생, 구성 스승(이이 선생)→정약용 선생(display_names.py, service._response).
모델 입력·저장된 대화는 옛 이름 그대로인지도 본다."""
import json

import pytest

from hunjang import config
from hunjang.display_names import rename_teachers
from hunjang.graph import model_messages
from hunjang.service import Runtime

OLD = ("표현 스승", "구성 스승", "이이 선생", "이이라")


@pytest.mark.parametrize("old, new", [
    # 훈장님이 스승을 부를 때(학습 데이터·목업 대사의 꼴)
    ("먼저 '문법의 정확성'부터 보세. 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네.",
     "먼저 '문법의 정확성'부터 보세. 이건 주시경 선생께서 잘 가르치시니 그분을 모셔 오겠네."),
    ("그래서 오늘은 표현 스승의 '단어 사용의 적절성' → 구성 스승의 '글 구조의 완결성' → 내가 직접 하는 '사고의 창의성' 수업을 하려 하네.",
     "그래서 오늘은 주시경 선생의 '단어 사용의 적절성' → 정약용 선생의 '글 구조의 완결성' → 내가 직접 하는 '사고의 창의성' 수업을 하려 하네."),
    ("다음은 '글 구조의 완결성'일세. 구성 스승께 보여 드리려면 자네 글을 도식으로 옮겨야 하니 잠시 기다리게.",
     "다음은 '글 구조의 완결성'일세. 정약용 선생께 보여 드리려면 자네 글을 도식으로 옮겨야 하니 잠시 기다리게."),
    ("구성 스승과의 공부를 마저 마치고 오게나.", "정약용 선생과의 공부를 마저 마치고 오게나."),
    # 겹친 이름은 한 번만
    ("자네 글을 도식으로 옮겨 두었네. 이제 구성 스승 이이 선생께서 글의 짜임을 함께 짚어 주실 걸세.",
     "자네 글을 도식으로 옮겨 두었네. 이제 정약용 선생께서 글의 짜임을 함께 짚어 주실 걸세."),
    # test_qa_1215.py N5 의 기대 문장(모델 쪽 기록은 옛 이름 그대로) → 화면에서는 새 이름
    ("이이 선생께 잘 배우고 왔는가? 평가에서는 자네 글이 문단 1개에 문장 44개라",
     "정약용 선생께 잘 배우고 왔는가? 평가에서는 자네 글이 문단 1개에 문장 44개라"),
    ("처음 뵙겠소, 이이라 하오.", "처음 뵙겠소, 정약용이라 하오."),
    # 스승의 자기소개. test_golden_b_1215.py 의 기대 문장 → 화면에서는 새 이름
    ("반갑소, 나는 표현 스승이오. 앞 수업 이야기는 훈장님께 들었소. 오늘은 낱말을 보겠소.",
     "반갑소, 나는 주시경이오. 앞 수업 이야기는 훈장님께 들었소. 오늘은 낱말을 보겠소."),
    # graph.py 의 서버 고정 문구(모델 쪽 기록은 그대로)
    ("앞의 '문법의 정확성' 공부는 고쳐 쓰기까지 가지 못했구먼. 표현 스승이 보여 준 바른 꼴을 꼭 다시 보게.",
     "앞의 '문법의 정확성' 공부는 고쳐 쓰기까지 가지 못했구먼. 주시경 선생이 보여 준 바른 꼴을 꼭 다시 보게."),
])
def test_rename_teachers(old, new):
    assert rename_teachers(old) == new


def test_rename_leaves_others():
    for t in ("'원고지 사용'은(는) 원고지 스승 몫일세.", "놀이이 선생", "윷놀이는 여럿이 하는 놀이이기 때문이다.", "", None):
        assert rename_teachers(t) == t


ESSAY = ("학교에서 숙제를 없애야 할까? 나는 숙제를 줄여야 한다고 생각한다. 숙제가 많으면 쉬는 시간이 사라진다. "
         "어떤 사람들은 숙제가 복습에 도움이 된다고 한다. 하지만 복습은 수업 시간에도 할수 있다. 따라서 숙제는 줄여야 한다.")


def _flow():
    """목업 모델로 표현 수업 → 구성(도식) 수업 끝까지. test_api 의 흐름과 같다."""
    rt = Runtime(config.load_params(overrides={"모델.backend": "mock"}), db_path=":memory:")
    ev = json.load(open(config.EXAMPLE_EVAL, encoding="utf-8"))
    ev["답안"]["문장"] = [{"i": i, "text": t} for i, t in enumerate(
        ["학교에서 숙제를 없애야 할까?", "나는 숙제를 줄여야 한다고 생각한다.", "숙제가 많으면 쉬는 시간이 사라진다.",
         "하지만 복습은 수업 시간에도 할수 있다.", "따라서 숙제는 줄여야 한다."], 1)]
    for it in ev["항목"]:
        it["score"] = {"글 구조의 완결성": 1, "문법의 정확성": 1}.get(it["이름"], 3)
    s = rt.submit("stu_names_1215", "seodang", "typed", ev["논제"], ESSAY, ev)
    turns = [rt.start(s["submission_id"])]
    sid = turns[0]["session_id"]
    turns.append(rt.message(sid, "네"))
    turns.append(rt.message(sid, "복습은 수업 시간에도 할 수 있다."))
    gid = turns[-1]["ui"]["lesson_id"]
    view = rt.lesson_view(gid)
    for _ in range(4):
        o = rt.lesson_action(gid, "give_up", {})
        if o["ended"]:
            break
    turns.append(o["turn"])
    return rt, sid, turns, view


def test_response_uses_display_names():
    rt, sid, turns, view = _flow()
    msgs = [m for t in turns for m in t["messages"]] + rt.get(sid)["messages"]
    names = {m["speaker"]: m["speaker_name"] for m in msgs}
    assert names["hunjang"] == "훈장님" and names["expression"] == "주시경 선생" and names["structure"] == "정약용 선생"
    assert names["student"] == "학생"
    said = [m["text"] for m in msgs if m["speaker"] != "student"]
    assert not [t for t in said if any(o in t for o in OLD)]                 # 스승 말에 옛 이름이 남지 않는다
    assert any("주시경 선생께서" in t for t in said)                         # 훈장님이 표현 스승을 모셔 올 때
    assert any("정약용 선생께" in t for t in said)                           # 도식 수업 앞뒤
    plan = {l["teacher"]: l["teacher_name"] for t in turns if t["lesson_plan"] for l in t["lesson_plan"]["lessons"]}
    assert plan["expression"] == "주시경 선생" and plan["structure"] == "정약용 선생"
    assert view["teacher_name"] == "정약용 선생"


def test_model_input_keeps_old_names():
    rt, sid, _, _ = _flow()
    st = rt._state(sid)
    stored = " ".join(m.get("content") or "" for m in st["messages"] if m["role"] in ("assistant", "event"))
    assert "표현 스승" in stored and "이이 선생" in stored                   # 저장된 대화는 옛 이름
    assert "주시경" not in stored and "정약용" not in stored
    sent = " ".join(m.get("content") or "" for m in model_messages(st, rt.params))
    assert "표현 스승" in sent and "주시경" not in sent and "정약용" not in sent   # 모델 입력도 옛 이름 그대로
