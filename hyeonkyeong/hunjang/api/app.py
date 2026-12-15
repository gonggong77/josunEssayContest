"""훈장님 서버(FastAPI). 앱(안드로이드)이 부른다. 명세: API.md

  uvicorn api.app:app --host 0.0.0.0 --port 8000      (hyeonkyeong/hunjang 폴더에서)
  모델 바꾸기: HUNJANG_BACKEND=ollama uvicorn api.app:app ...   (또는 params.yaml 모델.backend)
"""
import logging
import time
from typing import Any, Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from hunjang import mock_evaluator
from hunjang.accounts import Accounts, AuthError
from hunjang.service import Runtime, ServiceError

log = logging.getLogger("hunjang")
rt = Runtime()
app = FastAPI(title="조선논술대전 훈장님 서버", version=rt.params.get("판이름", "v1"),
              description="서당 훈장님 에이전트 API. 명세는 hyeonkyeong/hunjang/API.md")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

accounts = Accounts(rt.history)

METRICS = {"requests": 0, "turn_latency_ms": []}


@app.exception_handler(ServiceError)
async def _svc_err(request: Request, exc: ServiceError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.exception_handler(AuthError)
async def _auth_err(request: Request, exc: AuthError):
    return JSONResponse(status_code=exc.status, content={"detail": exc.detail})


@app.middleware("http")
async def _timing(request: Request, call_next):
    t0 = time.time()
    resp = await call_next(request)
    ms = int((time.time() - t0) * 1000)
    METRICS["requests"] += 1
    if request.url.path.startswith(("/seodang", "/lessons")) and request.method == "POST":
        METRICS["turn_latency_ms"] = (METRICS["turn_latency_ms"] + [ms])[-500:]
    resp.headers["X-Hunjang-Version"] = str(rt.params.get("판이름"))
    resp.headers["X-Latency-Ms"] = str(ms)
    return resp


class Topic(BaseModel):
    id: Optional[str] = None
    text: str


class SubmissionIn(BaseModel):
    student_id: str
    source: str = Field("seodang", description="seodang | gwageo")
    input_method: str = Field("typed", description="typed | ocr")
    topic: Topic
    text: str
    eval_json: Optional[dict[str, Any]] = None
    parent_id: Optional[str] = None


class SessionIn(BaseModel):
    submission_id: str


class MessageIn(BaseModel):
    text: str = ""
    selected_items: Optional[list[str]] = None


class RevisionIn(BaseModel):
    text: str
    eval_json: Optional[dict[str, Any]] = None


class ActionIn(BaseModel):
    op: str
    args: dict[str, Any] = {}


class MockEvalIn(BaseModel):
    topic_text: str
    text: str


@app.get("/health")
def health():
    return {"ok": True}


@app.get("/version")
def version():
    return rt.version()


@app.get("/metrics")
def metrics():
    lat = sorted(METRICS["turn_latency_ms"])
    pct = lambda p: lat[min(len(lat) - 1, int(len(lat) * p))] if lat else None  # noqa: E731
    return {"requests": METRICS["requests"], "turns": len(lat), "turn_latency_p50_ms": pct(0.5), "turn_latency_p95_ms": pct(0.95)}


@app.post("/submissions", status_code=201)
def submit(b: SubmissionIn):
    if not b.text.strip():
        raise HTTPException(400, "답안이 비었습니다.")
    return rt.submit(b.student_id, b.source, b.input_method, b.topic.model_dump(), b.text, b.eval_json, b.parent_id)


@app.get("/students/{student_id}/submissions")
def list_submissions(student_id: str):
    return {"submissions": rt.history.list(student_id)}


@app.get("/submissions/{submission_id}")
def get_submission(submission_id: str):
    try:
        return rt.history.get(submission_id)
    except KeyError:
        raise HTTPException(404, "없는 답안입니다.")


@app.post("/seodang/sessions", status_code=201)
def start_session(b: SessionIn):
    return rt.start(b.submission_id)


@app.get("/seodang/sessions/{session_id}")
def get_session(session_id: str):
    return rt.get(session_id)


@app.post("/seodang/sessions/{session_id}/messages")
def send_message(session_id: str, b: MessageIn):
    return rt.message(session_id, b.text, b.selected_items)


@app.post("/seodang/sessions/{session_id}/revision")
def revision(session_id: str, b: RevisionIn):
    if not b.text.strip():
        raise HTTPException(400, "고친 글이 비었습니다.")
    return rt.revision(session_id, b.text, b.eval_json)


@app.post("/seodang/sessions/{session_id}/leave")
def leave(session_id: str):
    return rt.leave(session_id)


@app.get("/lessons/{lesson_id}")
def lesson(lesson_id: str):
    return rt.lesson_view(lesson_id)


@app.post("/lessons/{lesson_id}/actions")
def lesson_action(lesson_id: str, b: ActionIn):
    return rt.lesson_action(lesson_id, b.op, b.args)


@app.post("/mock/evaluate")
def mock_evaluate(b: MockEvalIn):
    return mock_evaluator.evaluate(b.topic_text, b.text)


# ---------- 로그인 · 다른 사람의 과거시험 답안 ----------
class SignupIn(BaseModel):
    username: str
    password: str
    display_name: str


class LoginIn(BaseModel):
    username: str
    password: str


def _me(request: Request):
    auth = request.headers.get("authorization", "")
    return accounts.user_of(auth[7:] if auth.lower().startswith("bearer ") else None)


@app.post("/auth/signup", status_code=201)
def signup(b: SignupIn):
    return accounts.signup(b.username, b.password, b.display_name)


@app.post("/auth/login")
def login(b: LoginIn):
    return accounts.login(b.username, b.password)


@app.get("/gwageo/answers")
def gwageo_answers(week: int, request: Request):
    return accounts.answers(week, _me(request))


@app.get("/gwageo/answers/{submission_id}")
def gwageo_answer(submission_id: str, request: Request):
    return accounts.answer(submission_id, _me(request))


@app.post("/gwageo/answers/{submission_id}/like")
def gwageo_like(submission_id: str, request: Request):
    return accounts.toggle_like(submission_id, _me(request))
