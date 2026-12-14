"""내 기능 3개(문제생성·메모봇·OCR)를 앱이 부를 수 있게 묶은 FastAPI 서버.

실행(서버 166, hayoung/server 안에서):
    .venv/bin/python app.py                       # 0.0.0.0:8001
    또는  .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8001
    (저장소 루트에서: uvicorn app:app --app-dir hayoung/server --host 0.0.0.0 --port 8001)
반드시 worker 1개로 실행한다(모델을 프로세스마다 따로 올리게 됨).

모델 적재(서버 시작 시 한 번)
 - 문제생성: question_gen/ft/qg_service.py QGService(mode="adapter") — A.X 4.0 Light NF4 + v1 LoRA 어댑터
 - 메모봇: memo/memo_service.py MemoService — 위 A.X 원본(model/tok)을 공유, 부를 때 어댑터를 끈다(QGService._base())
 - OCR: 별도 작업 프로세스(ocr_worker.py)에서 돌리고, 이 서버와는 JSON 한 줄씩 주고받는다. 엔진은 OCR_ENGINE으로 고른다.
     kohand(기본): kohand_ocr.py KoHandOCR — server/.venv_ocr(paddlepaddle-gpu + paddleocr), 모델 캐시 server/.cache/
     axvl        : ocr/page/ocr_service.py PhotoOCR(quant="nf4") — ocr/page/.venv_tf4(transformers 4.53, A.X VL 원격 코드 제약)
GPU를 쓰는 호출은 asyncio.Lock 하나로 한 번에 하나씩 처리한다.

환경 변수(모두 선택)
 - QG_RUN_DIR   : 어댑터가 있는 run 폴더(기본 ../question_gen/runs/ax_qg_v1)
 - NEWS_OFFLINE : "1"이면 뉴스 API 대신 news_cache.json만(기본 "0", 키는 question_gen/.env)
 - OCR_ENGINE   : "kohand"(기본) 또는 "axvl"(예전 A.X VL)
 - OCR_PYTHON   : OCR 작업 프로세스를 돌릴 파이썬(기본 kohand → .venv_ocr/bin/python, axvl → ../ocr/page/.venv_tf4/bin/python)
 - CLAUDE_API_KEY / MEMO_CLAUDE_MODEL : 메모봇이 사전·위키백과로 답하지 못할 때 쓰는 Claude API 키와 모델(기본 claude-haiku-5-5).
                  환경 변수나 memo/.env·저장소 루트 .env에서 읽는다. 키가 없으면 "찾지 못했어요"로 답한다. .venv에 anthropic 설치 필요
 - LOAD_QG / LOAD_MEMO / LOAD_OCR : "0"이면 그 기능을 올리지 않음(기본 모두 "1")
 - QG_MODE      : "adapter"(기본, 이 프로세스에 A.X NF4 + 어댑터를 올림) 또는 "vllm"(모델을 올리지 않고 vLLM을 HTTP로 부름.
                  문제생성 = 어댑터 qg-lora, 판단·검수·메모봇 = 원본. VLLM_URL·QG_LORA_NAME·VLLM_BASE_NAME은 qg_service.py 참고)
 - PORT         : python app.py로 실행할 때 포트(기본 8001)
"""
import asyncio, base64, binascii, json, os, sys, tempfile, threading, time, traceback
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent                      # 저장소의 hayoung/ (서버 166에서는 ~/josun/)
QG_DIR = ROOT / "question_gen"
MEMO_DIR = ROOT / "memo"
OCR_DIR = ROOT / "ocr" / "page"
for p in (QG_DIR / "ft", QG_DIR, MEMO_DIR):
    sys.path.insert(0, str(p))

os.environ.setdefault("NEWS_OFFLINE", "0")  # 실제 정책브리핑 API(실패하면 policy_news가 news_cache.json으로 대체)
QG_RUN_DIR = Path(os.environ.get("QG_RUN_DIR") or QG_DIR / "runs" / "ax_qg_v1")
QG_MODE = os.environ.get("QG_MODE", "adapter").strip().lower()
OCR_ENGINE = os.environ.get("OCR_ENGINE", "kohand").strip().lower()
OCR_PYTHON = os.environ.get("OCR_PYTHON") or str(
    OCR_DIR / ".venv_tf4" / "bin" / "python" if OCR_ENGINE == "axvl" else HERE / ".venv_ocr" / "bin" / "python")
MAX_BODY = 20 * 1024 * 1024             # /ocr 요청 크기 한도 20MB

CATEGORIES = {"자유주제", "사회", "과학", "철학", "예체능"}
CATEGORY_EN = {"free": "자유주제", "society": "사회", "science": "과학", "philosophy": "철학", "arts": "예체능"}
MEMO_MODES = {"gwageo", "seodang"}


def _on(name):
    return os.environ.get(name, "1") != "0"


class LoopThread:
    """문제생성(QGService.recommend)은 안에서 모델 생성(동기)과 뉴스 MCP 호출(비동기)을 섞어 쓴다.
    그대로 부르면 생성하는 동안 서버 전체가 멈추므로(/health도 응답 못 함), 뉴스 MCP 연결과 문제생성을
    별도 스레드의 이벤트 루프에서 돌리고 결과만 기다린다."""

    def __init__(self):
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, name="qg-loop", daemon=True)
        self.thread.start()

    def run(self, coro):
        return asyncio.wrap_future(asyncio.run_coroutine_threadsafe(coro, self.loop))

    def stop(self):
        self.loop.call_soon_threadsafe(self.loop.stop)


class OCRWorker:
    """ocr_worker.py를 OCR 엔진용 파이썬으로 띄우고 JSON 한 줄씩 주고받는다."""

    def __init__(self, python):
        self.python, self.proc, self.info = python, None, {}

    async def start(self, timeout=600):
        self.proc = await asyncio.create_subprocess_exec(
            self.python, str(HERE / "ocr_worker.py"), cwd=str(HERE), env={**os.environ, "OCR_ENGINE": OCR_ENGINE},
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=None,  # stderr는 서버 로그로
            limit=64 * 1024 * 1024)
        line = await asyncio.wait_for(self.proc.stdout.readline(), timeout)
        if not line:
            raise RuntimeError(f"OCR 작업 프로세스가 시작하지 못함(종료 코드 {await self.proc.wait()})")
        self.info = json.loads(line)
        if not self.info.get("ready"):
            raise RuntimeError(f"OCR 적재 실패: {self.info.get('error')}")
        return self.info

    @property
    def alive(self):
        return self.proc is not None and self.proc.returncode is None

    async def call(self, req, timeout=300):
        if not self.alive:
            raise RuntimeError("OCR 작업 프로세스가 꺼져 있음")
        self.proc.stdin.write((json.dumps(req, ensure_ascii=False) + "\n").encode("utf-8"))
        await self.proc.stdin.drain()
        line = await asyncio.wait_for(self.proc.stdout.readline(), timeout)
        if not line:
            raise RuntimeError("OCR 작업 프로세스가 응답 없이 종료됨")
        return json.loads(line)

    async def close(self):
        if self.alive:
            self.proc.stdin.close()
            try:
                await asyncio.wait_for(self.proc.wait(), 30)
            except asyncio.TimeoutError:
                self.proc.kill()


class State:
    qg = None
    memo = None
    news = None
    ocr = None
    loop = None
    gpu = None              # asyncio.Lock: GPU를 쓰는 호출은 한 번에 하나씩
    status = {}             # 기능별 적재 결과


S = State()


@asynccontextmanager
async def lifespan(app):
    S.gpu = asyncio.Lock()
    S.status = {k: {"loaded": False} for k in ("qg", "memo", "ocr")}
    if _on("LOAD_QG") or _on("LOAD_MEMO"):
        S.loop = LoopThread()
        try:
            t = time.time()
            from news_client import NewsMCP
            from qg_service import QGService

            async def _load_qg():
                news = await NewsMCP().start()
                return news, QGService(str(QG_RUN_DIR), news, mode=QG_MODE)

            S.news, S.qg = await S.loop.run(_load_qg())
            S.status["qg"] = {"loaded": True, "sec": round(time.time() - t, 1), "run_dir": QG_RUN_DIR.name,
                              "news_offline": os.environ.get("NEWS_OFFLINE") == "1", "mode": QG_MODE}
            if QG_MODE == "vllm":
                S.status["qg"].update(vllm=S.qg.vllm_url, model=S.qg.lora_name)
        except Exception as e:
            traceback.print_exc()
            S.status["qg"] = {"loaded": False, "error": f"{type(e).__name__}: {e}"}
    if _on("LOAD_MEMO") and S.qg is not None:
        try:
            from memo_service import MemoService
            if QG_MODE == "vllm":
                S.memo = MemoService(chat_fn=S.qg.base_chat)  # vLLM의 원본 A.X(어댑터 없음)
            else:
                S.memo = MemoService(model=S.qg.model, tok=S.qg.tok)  # A.X 원본 공유(부를 때 어댑터 끔)
            S.status["memo"] = {"loaded": True, "shared_with": "qg", "dict_tool": S.memo.dict.fn is not None}
        except Exception as e:
            traceback.print_exc()
            S.status["memo"] = {"loaded": False, "error": f"{type(e).__name__}: {e}"}
    elif _on("LOAD_MEMO"):
        S.status["memo"] = {"loaded": False, "error": "문제생성 모델이 없어 공유할 수 없음"}
    if _on("LOAD_OCR"):
        try:
            t = time.time()
            S.ocr = OCRWorker(OCR_PYTHON)
            info = await S.ocr.start()
            S.status["ocr"] = {"loaded": True, "sec": round(time.time() - t, 1),
                               **{k: info[k] for k in ("engine", "quant", "gpu_gib") if k in info}}
        except Exception as e:
            traceback.print_exc()
            S.status["ocr"] = {"loaded": False, "error": f"{type(e).__name__}: {e}"}
    print("적재 결과:", json.dumps(S.status, ensure_ascii=False), flush=True)
    yield
    if S.ocr:
        await S.ocr.close()
    if S.news and S.loop:
        try:
            await asyncio.wait_for(S.loop.run(S.news.close()), 10)
        except Exception:
            pass
    if S.loop:
        S.loop.stop()


app = FastAPI(title="조선 논술 — 문제생성·메모봇·OCR API", version="0.1", lifespan=lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])


@app.middleware("http")
async def limit_body(request: Request, call_next):
    n = request.headers.get("content-length")
    if n and n.isdigit() and int(n) > MAX_BODY:
        return JSONResponse({"detail": "요청이 너무 커요(20MB까지)."}, status_code=413)
    return await call_next(request)


def _need(name):
    if getattr(S, name) is None:
        raise HTTPException(503, f"{name} 모델이 적재되지 않았어요: {S.status.get(name, {}).get('error', '')}")


# ---------------- 상태 ----------------
@app.get("/health")
async def health():
    models = dict(S.status)
    if S.ocr is not None and models.get("ocr", {}).get("loaded") and not S.ocr.alive:
        models["ocr"] = {**models["ocr"], "loaded": False, "error": "OCR 작업 프로세스가 종료됨"}
    return {"ok": True, "models": models, "gpu_busy": S.gpu.locked() if S.gpu else False}


@app.get("/status")
async def status():
    """/health에 claude_fallback(메모봇의 Claude API 키가 실제로 연결되는지)을 더한 것."""
    ok = S.memo is not None and await asyncio.to_thread(S.memo.claude.connected)
    return {**await health(), "claude_fallback": ok}


# ---------------- 문제생성 ----------------
class QGRecommendIn(BaseModel):
    student_id: str
    category: str
    text: str


class StudentIn(BaseModel):
    student_id: str


@app.post("/qg/recommend")
async def qg_recommend(body: QGRecommendIn):
    _need("qg")
    cat = CATEGORY_EN.get(body.category.strip().lower(), body.category.strip())
    if cat not in CATEGORIES:
        raise HTTPException(400, f"category는 {sorted(CATEGORIES)} 또는 {sorted(CATEGORY_EN)} 중 하나여야 해요.")
    if not body.text.strip():
        raise HTTPException(400, "text가 비었어요.")
    async with S.gpu:
        resp, meta = await S.loop.run(S.qg.recommend(cat, body.text, student_id=body.student_id))
    return {**resp, "meta": {"seconds": meta["seconds"]}}


@app.post("/qg/reset")
async def qg_reset(body: StudentIn):
    _need("qg")
    S.qg.reset(body.student_id)
    return {"ok": True}


# ---------------- 메모봇 ----------------
class MemoStartIn(BaseModel):
    session_id: str
    mode: str
    problem: str = ""


class MemoAskIn(BaseModel):
    question: str


def _remaining(session_id):
    from memo_service import LIMIT
    st = S.memo.sessions.get(session_id)
    if st is None:
        return None
    lim = LIMIT[st["mode"]]
    return None if lim is None else lim - st["count"]


def _memo_ask(session_id, question):
    with S.qg._base():  # 메모봇은 어댑터를 끈 A.X 원본으로 답한다
        return S.memo.ask(session_id, question)


@app.post("/memo/sessions")
async def memo_start(body: MemoStartIn):
    _need("memo")
    if body.mode not in MEMO_MODES:
        raise HTTPException(400, 'mode는 "gwageo" 또는 "seodang"이어야 해요.')
    if body.session_id in S.memo.sessions:
        # 이미 있는 세션(앱 재접속·화면 재진입 등)은 새로 만들지 않는다: 쓴 횟수·메모를 그대로 두고 지금 남은 횟수만.
        # 새로 시작하려면 먼저 submit(메모 삭제)해야 한다.
        return {"ok": True, "remaining": _remaining(body.session_id), "resumed": True}
    S.memo.start(body.session_id, body.mode, body.problem)
    return {"ok": True, "remaining": _remaining(body.session_id), "resumed": False}


@app.post("/memo/sessions/{session_id}/ask")
async def memo_ask(session_id: str, body: MemoAskIn):
    _need("memo")
    if not body.question.strip():
        raise HTTPException(400, "question이 비었어요.")
    if session_id not in S.memo.sessions:  # 세션이 없으면 서당 모드(제한 없음)로 자동 시작
        S.memo.start(session_id, "seodang", "")
    async with S.gpu:
        return await asyncio.to_thread(_memo_ask, session_id, body.question)


@app.post("/memo/sessions/{session_id}/submit")
async def memo_submit(session_id: str):
    _need("memo")
    existed = session_id in S.memo.sessions
    S.memo.submit(session_id)
    return {"ok": True, "deleted": existed}


@app.get("/memo/sessions/{session_id}/memos")
async def memo_list(session_id: str):
    _need("memo")
    return {"session_id": session_id, "exists": session_id in S.memo.sessions,
            "remaining": _remaining(session_id), "memos": S.memo.memos(session_id)}


# ---------------- OCR ----------------
IMAGE_EXT = {"image/jpeg": ".jpg", "image/jpg": ".jpg", "image/png": ".png", "image/webp": ".webp",
             "image/heic": ".heic", "image/bmp": ".bmp", "image/gif": ".gif"}


def _decode_image(b64, field):
    """'data:image/jpeg;base64,....' 또는 순수 base64 → (bytes, 확장자)"""
    ext = ".jpg"
    s = b64.strip()
    if s.startswith("data:"):
        head, _, s = s.partition(",")
        ext = IMAGE_EXT.get(head[5:].split(";")[0].lower(), ".jpg")
    s = "".join(s.split())
    s += "=" * (-len(s) % 4)
    try:
        data = base64.b64decode(s, validate=True)
    except (binascii.Error, ValueError):
        try:
            data = base64.urlsafe_b64decode(s)
        except (binascii.Error, ValueError):
            raise HTTPException(400, f"{field}가 올바른 base64가 아니에요.")
    if not data:
        raise HTTPException(400, f"{field}가 비었어요.")
    return data, ext


@app.post("/ocr")
async def ocr(request: Request):
    _need("ocr")
    raw = await request.body()
    if len(raw) > MAX_BODY:
        raise HTTPException(413, "요청이 너무 커요(20MB까지).")
    try:
        body = json.loads(raw)
    except ValueError:
        raise HTTPException(400, "JSON 형식이 아니에요.")
    if not isinstance(body, dict) or not body.get("image_b64"):
        raise HTTPException(400, "image_b64(답안 사진)가 필요해요.")
    answer, a_ext = _decode_image(body["image_b64"], "image_b64")
    topic = _decode_image(body["topic_image_b64"], "topic_image_b64") if body.get("topic_image_b64") else None
    with tempfile.TemporaryDirectory(prefix="josun_ocr_") as d:  # 읽고 나면 폴더째 지운다
        a_path = Path(d) / f"answer{a_ext}"
        a_path.write_bytes(answer)
        req = {"answer": str(a_path), "topic": None, "topic_text": body.get("topic_text"),
               "answer_id": body.get("answer_id")}
        if topic:
            t_path = Path(d) / f"topic{topic[1]}"
            t_path.write_bytes(topic[0])
            req["topic"] = str(t_path)
        async with S.gpu:
            try:
                res = await S.ocr.call(req)
            except Exception as e:
                raise HTTPException(503, f"OCR 처리 실패: {type(e).__name__}: {e}")
    if "worker_error" in res:
        raise HTTPException(500, f"OCR 처리 중 오류: {res['worker_error']}")
    return res


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host=os.environ.get("HOST", "0.0.0.0"), port=int(os.environ.get("PORT", "8001")), workers=1)
