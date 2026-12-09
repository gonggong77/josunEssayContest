"""구성 스승 노트북(hyeonkyeong/구성스승_도식수업.ipynb)을 그대로 불러 쓴다.

노트북이 원본이다. 여기서는 필요한 셀(상수·정답지 검증·수업 세션·평가 JSON 읽기·정답지 생성)만 실행한다.
정답지_테스트셋/run_eval.py 와 같은 방식이다. 노트북을 고치면 서버를 다시 켜면 반영된다.
"""
import json
import threading

from .config import NOTEBOOK

_ns = None
_lock = threading.Lock()
# 셀을 고르는 표지(셀 안에 이 글이 있으면 실행). 시연·검증 셀(가짜 LLM, 실제 모델 호출)은 실행하지 않는다.
WANTED = ("ALLOWED_EDGES =", "def validate_answer_key", "class LessonSession", "def needs_structure_lesson", "ROLE_PREFIX =")


def ns():
    global _ns
    with _lock:
        if _ns is None:
            nb = json.load(open(NOTEBOOK, encoding="utf-8"))
            space = {"__name__": "gusung"}
            exec("import json, re, random, os, time, copy, urllib.request, urllib.error, dataclasses, typing", space)
            for c in nb["cells"]:
                src = "".join(c["source"])
                if c["cell_type"] == "code" and any(w in src for w in WANTED):
                    exec(compile(src, f"{NOTEBOOK.name}", "exec"), space)
            missing = [n for n in ("validate_answer_key", "start_lesson", "make_answer_key", "LessonSession", "AnswerKeyGenError")
                       if n not in space]
            if missing:
                raise RuntimeError(f"구성 스승 노트북에서 {missing} 을(를) 찾지 못했다(셀 구조가 바뀌었는지 확인)")
            _ns = space
    return _ns


def make_answer_key(complete_fn, topic, sentences, style="direct", max_tries=3):
    """complete_fn(prompt, temperature=, seed=) -> str. 반환 (정답지, meta). 실패하면 노트북의 AnswerKeyGenError."""
    return ns()["make_answer_key"](complete_fn, topic, sentences, max_tries=max_tries, style=style)


def start_lesson(key, seed=None):
    return ns()["start_lesson"](key, seed=seed)


def errors():
    n = ns()
    return n["AnswerKeyError"], n["AnswerKeyGenError"], n["LessonError"]


def shape_labels():
    return dict(ns()["SHAPE_LABEL"])


def view_json(session):
    v = session.view()
    v = json.loads(json.dumps(v, ensure_ascii=False, default=lambda o: o.__dict__))
    return v


def result_json(r):
    if r is None:
        return None
    return {"ending": r.ending, "hints_used": r.hints_used, "solved_by_student": r.solved_by_student,
            "attempts": r.attempts, "message": r.message}
