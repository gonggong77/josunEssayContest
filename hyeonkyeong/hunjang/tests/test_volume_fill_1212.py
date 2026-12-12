"""훈장님 분량 훈수의 숫자를 서버가 바로잡는다(12/12, 앱 시험에서 267자·400자를 "2,667자"·"4,000자"로 말함)."""
import json

from hunjang.fill import fill_volume
from hunjang.graph import turn_volume

VOL = {"글자수": 267, "제시분량": 400}


def test_app_case_1212():
    t = "자네 글은 2,667자인데 제시한 4,000자보다 너무 짧구먼. 다음부터는 분량을 지켜 쓰는 연습을 하게나."
    shown, ch = fill_volume(t, VOL)
    assert shown == "자네 글은 267자인데 제시한 400자보다 너무 짧구먼. 다음부터는 분량을 지켜 쓰는 연습을 하게나."
    assert ch == [("2,667자", "267자"), ("4,000자", "400자")]


def test_correct_numbers_untouched():
    t = "자네 글은 267자인데 제시한 400자보다 짧구먼."
    assert fill_volume(t, VOL) == (t, [])


def test_goal_said_first_uses_hint():
    shown, _ = fill_volume("제시한 분량은 4000자인데 자네 글은 2667자로구먼.", VOL)
    assert shown == "제시한 분량은 400자인데 자네 글은 267자로구먼."


def test_one_right_one_wrong():
    shown, ch = fill_volume("자네 글은 267자인데 제시한 4,000자보다 짧구먼.", VOL)
    assert shown == "자네 글은 267자인데 제시한 400자보다 짧구먼." and len(ch) == 1


def test_comma_style_kept_for_big_numbers():
    shown, _ = fill_volume("자네 글은 1200자인데 제시한 8,000자보다 길구먼.", {"글자수": 1000, "제시분량": 800})
    assert shown == "자네 글은 1000자인데 제시한 800자보다 길구먼."
    shown, _ = fill_volume("자네 글은 12,000자로구먼.", {"글자수": 1200, "제시분량": 800})
    assert shown == "자네 글은 1,200자로구먼."


def test_no_volume_or_no_numbers():
    assert fill_volume("좋네, 다음 수업으로 넘어가세.", VOL) == ("좋네, 다음 수업으로 넘어가세.", [])
    assert fill_volume("자네 글은 2,667자로구먼.", None) == ("자네 글은 2,667자로구먼.", [])


def tool(name, content):
    return {"role": "tool", "name": name, "content": json.dumps(content, ensure_ascii=False)}


def test_turn_volume_only_right_after_volume_result():
    vol_res = {"lesson_id": "L1", "items": ["분량의 적절성"], "글자수": 267, "제시분량": 400, "판단": "제시 분량보다 짧았다"}
    msgs = [{"role": "user", "content": "네"}, {"role": "assistant", "content": ""}, tool("teach_content", vol_res)]
    assert turn_volume(msgs)["글자수"] == 267
    # 분량 뒤에 다른 도구(complete_lesson)가 왔으면 그 뒤 말은 건드리지 않는다
    assert turn_volume(msgs + [{"role": "assistant", "content": ""}, tool("complete_lesson", {"ok": True})]) is None
    # 다른 항목 수업 자료(teach_content이지만 분량 아님)
    assert turn_volume([{"role": "user", "content": "네"}, tool("teach_content", {"material": []})]) is None
    # 지난 턴의 분량 결과는 쓰지 않는다
    assert turn_volume([tool("teach_content", vol_res), {"role": "user", "content": "네"}]) is None
