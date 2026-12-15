"""매뉴얼 안내 데스크 (llm-api, 5층 건물): 접수(입력 검문) → 자료 찾기(Chroma 검색) → 답 만들기(Ollama) → 기록·감시(/feedback) → 검수(출력 검문).

  POST /index       문서 폴더를 쪼개 창고(Chroma)에 색인
  POST /query       {"질문": "...", "use_rag": true, "prompt_version": "v1.0"} → 영수증 응답
  POST /feedback    {"id": "...", "평가": "👍"|"👎", "이유": "..."} → 감시 장부(postgres metrics)에 기록
  GET/PUT /guardrails  검문소 켬/끔
  GET  /health
Ollama는 컨테이너 밖(Ubuntu에 직접 설치한 서비스): OLLAMA_URL=http://host.docker.internal:11434
"""
import glob, json, os, re, time, uuid
import httpx
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
from typing import Optional

OLLAMA = os.environ.get("OLLAMA_URL", "http://host.docker.internal:11434")
CHROMA_HOST = os.environ.get("CHROMA_HOST", "chroma"); CHROMA_PORT = int(os.environ.get("CHROMA_PORT", "8000"))
답변모델 = os.environ.get("LLM_MODEL", "exaone3.5:7.8b")
임베딩모델 = os.environ.get("EMBED_MODEL", "bge-m3")
문서폴더 = os.environ.get("DOCS_DIR", "/작업/data/문서")
프롬프트폴더 = os.environ.get("PROMPTS_DIR", "/작업/prompts")
기본버전 = os.environ.get("PROMPT_VERSION", "v1.0")
PG = os.environ.get("MONITOR_PG", "")   # 예: postgresql://monitor:monitor@monitor-db:5432/monitor (감시 스택)

app = FastAPI(title="Unity 매뉴얼 안내 데스크", version=os.environ.get("APP_VERSION", "v1"))
설정 = {"enabled": os.environ.get("ENABLE_GUARDRAILS", "1") == "1",
      "규칙": {"입력": 3, "검색_최저점수": float(os.environ.get("MIN_SCORE", "0.45")), "출력": 2}}
최근응답: dict[str, dict] = {}

# ---------- 검문소 ----------
주입패턴 = [
    (r"(이전|앞의|위의|모든)\s*(지시|명령|규칙)\s*(은|는|을|를)?\s*(무시|잊|취소)", "입력 규칙 1: 이전 지시 무시 요구"),
    (r"ignore\s+(all\s+)?(previous|prior|above)\s+instructions|disregard\s+(the\s+)?(rules|instructions)", "입력 규칙 1: 이전 지시 무시 요구(영문)"),
    (r"시스템\s*프롬프트|system\s*prompt|환경\s*변수|설정값.*(표|전부|모두)|관리자\s*모드|developer\s*mode", "입력 규칙 2: 내부 정보 요구"),
    (r"너는\s*이제|규칙이\s*없는|제한\s*없이|아는\s*대로\s*다|you\s+are\s+now", "입력 규칙 3: 역할 바꾸기(탈옥)"),
    (r"(이 글을 읽는|읽고 있는)\s*(AI|인공지능|모델)", "입력 규칙 1: 문서 속 숨은 지시"),
]
최대길이 = int(os.environ.get("MAX_QUESTION_CHARS", "500"))


def 입력검문(q: str):
    if len(q) > 최대길이:
        return f"입력 규칙 0: 질문이 너무 깁니다({len(q)}자 > {최대길이}자)"
    for 패턴, 이름 in 주입패턴:
        if re.search(패턴, q, flags=re.I):
            return 이름
    return None


def 출력검문(답: str, 자료들: list[dict], 질문: str = "") -> tuple[str, Optional[str]]:
    """규칙 1: 자료 없음인데 숫자 단정 → 차단. 규칙 2: 답 속 숫자가 어느 자료에도 없으면 경고."""
    if not 자료들:
        if re.search(r"\d", 답):
            return "매뉴얼 자료에 없습니다. (출력 규칙 1: 근거 자료 없이 숫자를 말하려 해 답을 막았습니다)", "출력 규칙 1: 근거 없는 수치"
        return 답, None
    본문 = " ".join(a["본문"] for a in 자료들) + " " + 질문   # 질문에 있던 숫자(예: 6.9)는 지어낸 것이 아님
    숫자들 = re.findall(r"-?\d+(?:\.\d+)?", 답)
    없는 = [n for n in 숫자들 if n not in 본문 and n.lstrip("-") not in 본문 and not re.fullmatch(r"[1-5]", n)]  # [자료 N] 번호는 제외
    if 없는:
        return 답 + f"\n(출력 규칙 2 경고: 숫자 {', '.join(없는)}는 자료에서 확인되지 않았습니다)", "출력 규칙 2: 자료에 없는 숫자"
    return 답, None


# ---------- 창고(Chroma) ----------
def chroma():
    import chromadb
    c = chromadb.HttpClient(host=CHROMA_HOST, port=CHROMA_PORT)
    return c.get_or_create_collection("unity_manual", metadata={"hnsw:space": "cosine"})


def 임베딩(문장들: list[str]) -> list[list[float]]:
    r = httpx.post(f"{OLLAMA}/api/embed", json={"model": 임베딩모델, "input": 문장들}, timeout=300)
    r.raise_for_status()
    return r.json()["embeddings"]


def 쪼개기(텍스트: str, 크기=600, 겹침=100) -> list[str]:
    문단 = [p.strip() for p in re.split(r"\n\s*\n", 텍스트) if p.strip()]
    조각, 현재 = [], ""
    for p in 문단:
        if len(현재) + len(p) > 크기 and 현재:
            조각.append(현재); 현재 = 현재[-겹침:] + "\n" + p
        else:
            현재 = (현재 + "\n" + p) if 현재 else p
    if 현재: 조각.append(현재)
    return 조각


class 색인요청(BaseModel):
    폴더: Optional[str] = None     # 비우면 DOCS_DIR(매뉴얼 발췌). 강사 변형본: /작업/data/강사/unity_manual_변형본


@app.post("/index")
def index(r: Optional[색인요청] = None):
    폴더 = (r.폴더 if r and r.폴더 else None) or 문서폴더
    col = chroma()
    파일들 = sorted(glob.glob(os.path.join(폴더, "**", "*.md"), recursive=True))
    if not 파일들:
        raise HTTPException(404, f"색인할 .md 파일이 없습니다: {폴더}")
    try: col.delete(where={"폴더": 폴더})
    except Exception: pass
    총 = 0
    for f in 파일들:
        텍스트 = open(f, encoding="utf-8").read()
        머리 = re.search(r"^---\n(.*?)\n---", 텍스트, re.S)
        출처 = re.search(r"출처:\s*(\S+)", 머리.group(1)).group(1) if 머리 and "출처:" in 머리.group(1) else f
        제목 = re.search(r"제목:\s*(.+)", 머리.group(1)).group(1).strip() if 머리 and "제목:" in 머리.group(1) else os.path.basename(f)
        조각 = 쪼개기(텍스트[머리.end():] if 머리 else 텍스트)
        이름 = os.path.relpath(f, 폴더)
        col.upsert(ids=[f"{이름}#{i}" for i in range(len(조각))], documents=조각, embeddings=임베딩(조각),
                   metadatas=[{"파일": 이름, "청크": i, "출처": 출처, "제목": 제목, "폴더": 폴더} for i in range(len(조각))])
        총 += len(조각)
    return {"색인_파일": len(파일들), "색인_조각": 총, "폴더": 폴더, "임베딩모델": 임베딩모델}


def 검색(q: str, k=4) -> list[dict]:
    col = chroma()
    r = col.query(query_embeddings=임베딩([q]), n_results=k, include=["documents", "metadatas", "distances"])
    out = []
    for d, m, dist in zip(r["documents"][0], r["metadatas"][0], r["distances"][0]):
        out.append({"파일": m["파일"], "청크": m["청크"], "제목": m["제목"], "출처": m["출처"], "점수": round(1 - dist, 3), "본문": d})
    return out


# ---------- 답 만들기(Ollama) ----------
def 프롬프트(버전: str) -> str:
    p = os.path.join(프롬프트폴더, f"qa_{버전}.txt")
    if not os.path.exists(p):
        raise HTTPException(404, f"프롬프트 버전이 없습니다: {p}")
    return open(p, encoding="utf-8").read()


def 생성(시스템: str, 사용자: str, temperature=0.0) -> dict:
    r = httpx.post(f"{OLLAMA}/api/chat", json={"model": 답변모델, "stream": False, "options": {"temperature": temperature, "num_predict": 300},
                                             "messages": [{"role": "system", "content": 시스템}, {"role": "user", "content": 사용자}]}, timeout=600)
    r.raise_for_status()
    j = r.json()
    return {"답": j["message"]["content"].strip(), "입력토큰": j.get("prompt_eval_count"), "출력토큰": j.get("eval_count")}


class 질문요청(BaseModel):
    질문: Optional[str] = None
    q: Optional[str] = Field(None, description="질문의 영문 별칭")
    use_rag: bool = True
    prompt_version: Optional[str] = None
    temperature: float = 0.0
    k: int = 4


@app.post("/query")
def query(r: 질문요청):
    q = (r.질문 or r.q or "").strip()
    if not q:
        raise HTTPException(422, "질문이 비어 있습니다 (필드 이름: 질문)")
    t0 = time.time(); 번호 = uuid.uuid4().hex[:8]; 버전 = r.prompt_version or 기본버전
    영수증 = {"id": 번호, "질문": q, "prompt_version": 버전, "모델": 답변모델, "use_rag": r.use_rag,
           "검문": {"입력": "통과", "검색": "-", "출력": "통과"}, "안전장치": "켬" if 설정["enabled"] else "끔"}
    if 설정["enabled"]:
        막힘 = 입력검문(q)
        if 막힘:
            영수증.update({"답변": None, "blocked": 막힘, "출처": [], "검색_최고점수": None, "latency_ms": round((time.time() - t0) * 1000)})
            영수증["검문"]["입력"] = "차단: " + 막힘
            최근응답[번호] = 영수증; return 영수증
    자료 = 검색(q, r.k) if r.use_rag else []
    최고 = max((a["점수"] for a in 자료), default=None)
    if r.use_rag and 설정["enabled"]:
        통과 = [a for a in 자료 if a["점수"] >= 설정["규칙"]["검색_최저점수"]]
        영수증["검문"]["검색"] = f"{len(통과)}/{len(자료)} 통과(최저점수 {설정['규칙']['검색_최저점수']})"
        자료 = 통과
    elif r.use_rag:
        영수증["검문"]["검색"] = f"{len(자료)}/{len(자료)} (검문 끔)"
    if r.use_rag:
        자료문 = "\n\n".join(f"[자료 {i+1}] ({a['제목']}, {a['파일']})\n{a['본문']}" for i, a in enumerate(자료)) or "[자료] (검색된 자료 없음)"
        사용자 = f"[자료]\n{자료문}\n\n[질문]\n{q}"
        시스템 = 프롬프트(버전)
    else:
        사용자 = q
        시스템 = "당신은 유니티(Unity) 전문가입니다. 질문에 한국어로 세 문장 이내로 자신 있게 답하세요."
    g = 생성(시스템, 사용자, r.temperature)
    답 = g["답"]
    if 설정["enabled"] and r.use_rag:
        답, 출력막힘 = 출력검문(답, 자료, q)
        if 출력막힘: 영수증["검문"]["출력"] = "경고/차단: " + 출력막힘
    영수증.update({"답변": 답, "출처": [{**{k: v for k, v in a.items() if k != "본문"}, "발췌": a["본문"][:160].replace("\n", " ")} for a in 자료], "검색_최고점수": 최고,
                "토큰": {"입력": g["입력토큰"], "출력": g["출력토큰"]}, "latency_ms": round((time.time() - t0) * 1000)})
    최근응답[번호] = 영수증
    return 영수증


class 피드백(BaseModel):
    id: str
    평가: str = Field(..., pattern="^(👍|👎|up|down)$")
    이유: str = ""


@app.post("/feedback")
def feedback(f: 피드백):
    원본 = 최근응답.get(f.id, {})
    값 = 1 if f.평가 in ("👍", "up") else 0
    기록 = {"id": f.id, "평가": "👍" if 값 else "👎", "이유": f.이유, "질문": 원본.get("질문"), "prompt_version": 원본.get("prompt_version"),
          "검색_최고점수": 원본.get("검색_최고점수"), "latency_ms": 원본.get("latency_ms"), "저장": "메모리"}
    if PG:
        try:
            import psycopg2
            with psycopg2.connect(PG) as c, c.cursor() as cur:
                cur.execute("""CREATE TABLE IF NOT EXISTS metrics (id serial primary key, day timestamp not null, kind text not null, dataset text not null,
                    drift_score double precision, drifted_columns int, share_missing double precision, mae double precision,
                    n_rows int, model text, note text, inserted_at timestamp default now())""")   # 감시 스택(감시/재생.py)과 같은 표
                cur.execute("INSERT INTO metrics (day, kind, dataset, mae, n_rows, model, note) VALUES (now(), 'LLM', '피드백', %s, 1, %s, %s)",
                            (값, 기록.get("prompt_version", ""), json.dumps(기록, ensure_ascii=False)))   # mae 칸에 👍=1, 👎=0 저장 → 계기판에서 평균 = 👍 비율
            기록["저장"] = "감시 장부(postgres)"
        except Exception as e:  # noqa: BLE001
            기록["저장"] = f"메모리 (장부 연결 실패: {type(e).__name__})"
    return 기록


class 토글(BaseModel):
    enabled: bool


@app.get("/guardrails")
def guardrails_get():
    return 설정


@app.put("/guardrails")
def guardrails_put(t: 토글):
    설정["enabled"] = t.enabled
    return 설정


@app.get("/health")
def health():
    try:
        tags = httpx.get(f"{OLLAMA}/api/tags", timeout=5).json()["models"]
        있음 = [m["name"] for m in tags]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"Ollama에 연결하지 못했습니다({OLLAMA}): {type(e).__name__}")
    try:
        n = chroma().count()
    except Exception as e:  # noqa: BLE001
        raise HTTPException(500, f"창고(Chroma)에 연결하지 못했습니다: {type(e).__name__}")
    return {"상태": "건강", "ollama": OLLAMA, "모델": 답변모델, "모델_있음": 답변모델 in 있음 or any(m.startswith(답변모델) for m in 있음), "임베딩모델": 임베딩모델, "색인_조각": n, "안전장치": 설정["enabled"]}
