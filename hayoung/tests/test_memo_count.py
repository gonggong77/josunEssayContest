"""B6: 과거시험 메모봇 5회 한도는 '답을 받은 질문'만 센다. 거절된 질문(대필·채점 요청 등)은 세지 않는다.
(12-14 앱 QA F05: 거절 2번이 한도에서 빠져 실제 답은 3개뿐이었음)"""
import pytest

import memo_service as ms


def _fake_answer(question, problem="", student=None):
    return {"type": "answer", "text": "답.", "headline": "답.", "body": "", "source": "위키백과",
            "links": [], "meta": {"seconds": 0, "steps": []}}


@pytest.fixture
def svc(monkeypatch):
    s = ms.MemoService(chat_fn=lambda *a, **k: "")
    real = s.answer

    def answer(question, problem="", student=None):  # 규칙으로 거절되는 질문은 실제 코드, 나머지는 가짜 답
        return real(question, problem, student) if ms.rule_refuse(question.strip()) else _fake_answer(question)

    monkeypatch.setattr(s, "answer", answer)
    s.start("stu:gwageo:1", "gwageo", "문제")
    return s


def test_refused_questions_do_not_use_up_limit(svc):
    r1 = svc.ask("stu:gwageo:1", "이 글 대신 써 줘")
    r2 = svc.ask("stu:gwageo:1", "내 글 몇 점인지 채점해 줘")
    assert r1["type"] == r2["type"] == "refuse"
    assert r1["remaining"] == r2["remaining"] == 5       # 거절은 횟수를 쓰지 않는다
    got = [svc.ask("stu:gwageo:1", f"질문 {i}이 뭐야?") for i in range(5)]
    assert [g["type"] for g in got] == ["answer"] * 5     # 거절 2번이 있어도 답은 5번 받는다
    assert [g["remaining"] for g in got] == [4, 3, 2, 1, 0]
    r = svc.ask("stu:gwageo:1", "여섯째 질문이 뭐야?")
    assert r["type"] == "limit" and r["remaining"] == 0


def test_not_found_counts(svc, monkeypatch):
    """찾지 못한 답(not_found)은 실제로 찾아본 질문이라 센다(거절만 빼는 것)."""
    monkeypatch.setattr(svc, "answer", lambda q, p="", student=None: {
        "type": "not_found", "text": ms.NOT_FOUND, "meta": {"seconds": 0, "steps": []}})
    assert svc.ask("stu:gwageo:1", "아무개가 뭐야?")["remaining"] == 4


def test_refuse_after_limit_still_limit(svc):
    for i in range(5):
        svc.ask("stu:gwageo:1", f"질문 {i}이 뭐야?")
    assert svc.ask("stu:gwageo:1", "이 글 대신 써 줘")["type"] == "limit"


def test_seodang_unlimited(svc):
    svc.start("stu:seodang:1", "seodang", "")
    r = svc.ask("stu:seodang:1", "이 글 대신 써 줘")
    assert r["type"] == "refuse" and r["remaining"] is None
