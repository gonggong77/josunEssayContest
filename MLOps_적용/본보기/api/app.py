"""따릉이 소요시간 예측 API (bike-api). make 빌드 가 이미지로 만들고, k8s/qa/bike-api.yaml 설계도로 클러스터에 띄운다.

  GET  /health   → 준비됐는지(모델을 다 읽은 뒤부터 답한다. UNHEALTHY_AFTER 초 뒤부터는 일부러 500을 돌려준다: 생존 검사 실습용)
  GET  /version  → 어느 모델(주소와 버전), 어느 이미지, 어느 파드인가
  POST /predict  → {"주행거리_m":2300, ...} → {"소요시간_분": 13.5, "모델": …, "모델_버전": …, "파드": …}

요청은 두 번 검사한다. 통과하지 못하면 모델까지 가지 않고 422로 돌려보낸다.
  형식 검사: 값 여덟 개가 다 있는지, 숫자인지(아래 '요청' 틀)
  입력 검사: 값이 허용 범위 안인지(스키마/허용범위.yaml, src/스키마.py)
모델은 시작할 때 한 번 읽는다(별칭 champion이 그때 가리키던 버전). 별칭이 옮겨 가도 이미 떠 있는 파드는 다시 띄워야 새 버전을 읽는다.
"""
import os, socket, time
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "src"))
import 예측 as 예측모듈                      # noqa: E402
from 예측 import 예측, 모델주소, 불러오기   # noqa: E402
from 스키마 import 검사                      # noqa: E402

app = FastAPI(title="따릉이 소요시간 예측기", version=os.environ.get("APP_VERSION", "v1"))
시작시각 = time.time()
UNHEALTHY_AFTER = float(os.environ.get("UNHEALTHY_AFTER", "0"))   # 0이면 항상 건강
결함 = os.environ.get("BUG", "")          # 결함 이미지용: "초단위"면 분 대신 초를 돌려준다(겉보기엔 정상)
if os.environ.get("CRASH_ON_START") == "1":  # 시작하자마자 죽는 이미지용(CrashLoopBackOff)
    raise SystemExit("설정 파일 '/앱/설정/모델.yaml'을 찾을 수 없습니다 (CRASH_ON_START)")


class 요청(BaseModel):
    주행거리_m: float = Field(..., description="주행거리(m)")
    직선거리_km: float
    시: int
    요일: int
    기온_C: float
    강수_mm: float
    풍속_ms: float
    습도_pct: float


def 누가답했나() -> dict:
    """응답에 함께 적는 것: 어느 이미지, 어느 모델(주소, 버전, 그 모델을 만든 실행), 어느 파드."""
    정보 = 예측모듈.모델정보() if hasattr(예측모듈, "모델정보") else {}
    버전 = 정보.get("버전")
    return {"앱_버전": app.version, "모델": 모델주소(), "모델_버전": int(버전) if str(버전).isdigit() else 버전, "모델_실행": 정보.get("실행"),
            "파드": socket.gethostname()}


@app.exception_handler(RequestValidationError)
async def 형식오류(request: Request, exc: RequestValidationError):
    """값이 빠졌거나 숫자가 아닌 요청. 모델까지 가지 않는다."""
    문제 = []
    for e in exc.errors():
        열 = ".".join(str(x) for x in e.get("loc", ()) if x != "body") or "요청"
        종류 = e.get("type", "")
        if 종류 == "missing":
            문제.append(f"{열}: 값이 빠졌습니다")
        elif 종류 == "int_from_float":
            문제.append(f"{열}: 정수여야 합니다 (받은 값 {e.get('input')!r})")
        elif "parsing" in 종류 or 종류.endswith("_type"):
            문제.append(f"{열}: 숫자여야 합니다 (받은 값 {e.get('input')!r})")
        elif 종류 == "json_invalid":
            문제.append("요청의 몸통이 JSON 형식이 아닙니다")
        else:
            문제.append(f"{열}: {e.get('msg', '형식이 맞지 않습니다')}")
    return JSONResponse(status_code=422, content={"detail": {"형식 검사": 문제}})


@app.on_event("startup")
def 모델준비():
    불러오기()


@app.get("/health")
def health():
    if UNHEALTHY_AFTER and time.time() - 시작시각 > UNHEALTHY_AFTER:
        raise HTTPException(status_code=500, detail="응답하지 않는 상태입니다 (UNHEALTHY_AFTER 경과)")
    return {"상태": "건강", "가동_초": round(time.time() - 시작시각)}


@app.get("/version")
def version():
    return 누가답했나()


@app.post("/predict")
def predict(r: 요청):
    입력 = r.model_dump()
    문제 = 검사(입력)
    if 문제:
        raise HTTPException(status_code=422, detail={"입력 검사": 문제})
    분 = 예측(입력)
    if 결함 == "초단위":
        분 = 분 * 60          # 결함: 단위가 초로 바뀌었는데 이름은 그대로 '분'
    return {"소요시간_분": round(분, 1), **누가답했나()}
