"""여섯째 날의 승인, 배포, 조금씩, 계보가 함께 쓰는 것. 이 PC의 Ubuntu에서 바로 돈다(표준 라이브러리만 쓴다).

  이름        예측 API(Deployment bike-api, 네임스페이스 qa), 모델 레지스트리의 모델 이름, 별칭 둘(champion은 지금 쓰는 모델, challenger는 후보)
  묻기        모델 레지스트리와 실험 기록 서버(MLflow)에 REST 주소로 묻는다. MLflow 패키지는 바탕 이미지 안에만 있어서 여기서는 쓰지 않는다
  쿠베        kubectl을 부른다
  승인 기록    승인기록.md에 한 줄씩 쌓는다
  화면 글      한글 폭에 맞춘 표, 숫자 뒤의 조사

모델 버전마다 남기는 기록(모델 레지스트리의 그 버전에 붙는다. make 모델목록 에는 보이지 않고, 이 도구들이 읽는다)
  학습한_달, 데이터_번호, 견줄_달                    make 재학습 이 남긴다
  판정, 판정_기준_분, 판정_차이_분, 판정_지금_버전 …    make 견주기 기준=… 이 남긴다
  승인자, 승인_때, 승인_전_버전                       make 승인 이 남긴다
  내보낸_때                                        make 배포 가 남긴다"""
import datetime
import json
import os
import pathlib
import re
import subprocess
import sys
import unicodedata
import urllib.error
import urllib.parse
import urllib.request

킷 = pathlib.Path(__file__).resolve().parent.parent
네임스페이스 = os.environ.get("API_NS", "qa")                      # 예측 API가 떠 있는 네임스페이스(다섯째 날 주제 20)
API = os.environ.get("API_NAME", "bike-api")             # 예측 API의 Deployment와 Service 이름
새API = API + "-new"                                     # 조금씩 내보낼 때 새 모델 버전의 파드를 띄우는 Deployment
지금별칭, 후보별칭 = "champion", "challenger"
서버 = os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000").rstrip("/")
기록파일 = 킷 / os.environ.get("APPROVAL_FILE", "승인기록.md")      # 승인 기록 파일. 강사가 연습용으로 돌릴 때만 다른 자리를 준다
한국시각 = datetime.timezone(datetime.timedelta(hours=9))
기록머리 = ("# 승인 기록 (사람이 이름을 남기는 자리)\n\n"
        "| 승인한 때 | 승인자 | 모델 | 바꾸는 모델 버전 | 기준 | 차이 | 판정 |\n|---|---|---|---|---|---|---|\n")


class 닿지않음(Exception):
    """실험 기록 서버나 클러스터가 답하지 않는다."""


def 멈춤(글, 코드=0):
    """한 줄(또는 몇 줄)로 알리고 끝낸다. 오류 추적을 찍지 않는다. 수업에서 일부러 보는 멈춤은 코드 0이다(make가 실패 줄을 덧붙이지 않게)."""
    print(글)
    sys.exit(코드)


# ---------------------------------------------------------------- 화면 글
def 폭(글) -> int:
    """터미널에서 차지하는 칸 수(한글은 두 칸)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(글))


def 칸(글, 너비: int, 오른쪽=False) -> str:
    글 = str(글)
    빈 = " " * max(너비 - 폭(글), 0)
    return 빈 + 글 if 오른쪽 else 글 + 빈


def 표(머리: list, 줄들: list, 오른쪽=frozenset(), 들여=2) -> str:
    너비 = [max(폭(x) for x in 열) for 열 in zip(머리, *줄들)]
    return "\n".join(" " * 들여 + "  ".join(칸(x, w, i in 오른쪽) for i, (x, w) in enumerate(zip(줄, 너비))).rstrip() for 줄 in [머리, *줄들])


def 으로(값) -> str:
    """숫자 뒤에 '로'나 '으로'를 붙인다(1로, 2로, 3으로, 10으로)."""
    return f"{값}{'으로' if str(값).strip()[-1:] in '036' else '로'}"


def 조사(값, 받침있음: str, 받침없음: str) -> str:
    """숫자 뒤의 조사를 읽는 소리로 고른다: 조사(3, '을', '를')은 '3을', 조사(2, '은', '는')은 '2는'."""
    return f"{값}{받침있음 if str(값).strip()[-1:] in '013678' else 받침없음}"


def 분글(값) -> str:
    """0.5는 '0.5분', 1.0은 '1분'."""
    try:
        return f"{float(값):g}분"
    except (TypeError, ValueError):
        return f"{값}분"


def 지금시각(꼴="%Y-%m-%d %H:%M") -> str:
    return datetime.datetime.now(한국시각).strftime(꼴)


# ---------------------------------------------------------------- 모델 레지스트리와 실험 기록 서버(REST)
def 모델이름() -> str:
    """설정 파일(params.yaml)의 등록이름. 못 읽으면 bike-duration."""
    if os.environ.get("REGISTERED_MODEL"):
        return os.environ["REGISTERED_MODEL"]
    try:
        m = re.search(r"^\s*등록이름:\s*([A-Za-z0-9_.\-]+)", (킷 / "params.yaml").read_text(encoding="utf-8"), re.M)
        return m.group(1) if m else "bike-duration"
    except OSError:
        return "bike-duration"


def 묻기(방법: str, 경로: str, **값):
    """MLflow의 REST 주소에 묻는다. 없는 것을 물으면 None, 서버에 닿지 않으면 닿지않음."""
    주소, 몸 = f"{서버}/api/2.0/mlflow/{경로}", None
    if 방법 == "GET":
        if 값:
            주소 += "?" + urllib.parse.urlencode(값)
    else:
        몸 = json.dumps(값, ensure_ascii=False).encode()
    요청 = urllib.request.Request(주소, data=몸, method=방법, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(요청, timeout=10) as r:
            글 = r.read().decode()
            return json.loads(글) if 글.strip() else {}
    except urllib.error.HTTPError as e:
        글 = e.read().decode(errors="replace")
        if e.code == 404 or "RESOURCE_DOES_NOT_EXIST" in 글 or "not found" in 글.lower():
            return None
        raise 닿지않음(f"실험 기록 서버가 오류로 답했습니다(코드 {e.code}): {글[:160]}")
    except Exception as e:  # noqa: BLE001  (연결 거부, 시간 초과)
        raise 닿지않음(str(getattr(e, "reason", e)))


def _버전꼴(mv: dict) -> dict:
    return {"버전": int(mv["version"]), "실행": mv.get("run_id") or "", "기록": {t["key"]: t.get("value", "") for t in mv.get("tags", [])}}


def 별칭버전(모델: str, 별칭: str):
    """별칭이 가리키는 버전. {'버전': 3, '실행': 실행 번호, '기록': {…}} 또는 None."""
    답 = 묻기("GET", "registered-models/alias", name=모델, alias=별칭)
    return _버전꼴(답["model_version"]) if 답 and 답.get("model_version") else None


def 버전정보(모델: str, 버전):
    답 = 묻기("GET", "model-versions/get", name=모델, version=str(버전))
    return _버전꼴(답["model_version"]) if 답 and 답.get("model_version") else None


def 기록남기기(모델: str, 버전, **기록):
    """그 모델 버전에 기록을 붙인다(이미 있으면 새 값으로 바뀐다)."""
    for 키, 값 in 기록.items():
        묻기("POST", "model-versions/set-tag", name=모델, version=str(버전), key=키, value=str(값))


def 별칭옮기기(모델: str, 별칭: str, 버전):
    묻기("POST", "registered-models/alias", name=모델, alias=별칭, version=str(버전))


def 별칭떼기(모델: str, 별칭: str):
    묻기("DELETE", "registered-models/alias", name=모델, alias=별칭)


def 실행정보(실행번호: str):
    """실험 기록의 실행 하나. {'설정': {…}, '오차': …, '이름표': …} 또는 None."""
    답 = 묻기("GET", "runs/get", run_id=실행번호) if 실행번호 else None
    if not 답 or "run" not in 답:
        return None
    자료 = 답["run"].get("data", {})
    지표 = {m["key"]: m.get("value") for m in 자료.get("metrics", [])}
    return {"설정": {p["key"]: p.get("value", "") for p in 자료.get("params", [])}, "오차": 지표.get("MAE_분"),
            "이름표": 답["run"].get("info", {}).get("run_name", "")}


def 서버없음글() -> str:
    return (f"실험 기록 서버({서버})가 답하지 않습니다.\n"
            "  먼저 켭니다: make 시작 스택=공용   (30초쯤 기다린 뒤 같은 명령을 다시 칩니다)")


def 판정글(기록: dict) -> str:
    """모델 버전의 기록에서 '기준 0.5분 넘게, 차이 0.649분, 통과' 꼴을 만든다. 판정이 없으면 빈 글."""
    if not 기록.get("판정"):
        return ""
    return f"기준 {분글(기록.get('판정_기준_분', '?'))} 넘게, 차이 {기록.get('판정_차이_분', '?')}분, {기록['판정']}"


# ---------------------------------------------------------------- 쿠버네티스
def 쿠베(*인자, 입력=None, 보이게=False, 시간=600):
    """kubectl을 부른다. (종료 코드, 출력). 보이게=True면 kubectl의 글이 화면에 그대로 나오고 출력은 빈 글이다."""
    if 보이게:
        sys.stdout.flush()                           # 화면이 아니라 파일이나 다른 명령으로 이어져 있어도 줄의 차례가 섞이지 않게
    try:
        r = subprocess.run(["kubectl", *인자], input=입력, text=True, timeout=시간,
                           stdout=None if 보이게 else subprocess.PIPE, stderr=None if 보이게 else subprocess.STDOUT)
    except FileNotFoundError:
        raise 닿지않음("kubectl 명령이 없습니다. 셋째 날 준비(4_셋째날_준비.sh)를 먼저 실행합니다.")
    except subprocess.TimeoutExpired:
        return 124, ""
    return r.returncode, (r.stdout or "") if not 보이게 else ""


def 설계읽기(이름: str):
    """떠 있는 Deployment를 읽는다. 없으면 None, 클러스터가 답하지 않으면 닿지않음."""
    코드, 글 = 쿠베("get", "deploy", 이름, "-n", 네임스페이스, "-o", "json", 시간=30)
    if 코드 == 0:
        return json.loads(글)
    if "NotFound" in 글 or "not found" in 글:
        return None
    raise 닿지않음((글.strip().splitlines() or ["kubectl이 답하지 않습니다"])[-1][:200])


def 클러스터없음글(까닭="") -> str:
    return ("쿠버네티스 클러스터가 답하지 않습니다." + (f" ({까닭})" if 까닭 else "") + "\n"
            "  클러스터가 있는지 봅니다: kubectl get nodes   (없으면 make 클러스터)")


def API없음글() -> str:
    return (f"예측 API({API})가 {네임스페이스} 네임스페이스에 떠 있지 않습니다.\n"
            f"  다섯째 날 주제 20의 차례로 띄웁니다: make 빌드   그다음 kubectl apply -f k8s/{네임스페이스}/{API}.yaml")


def 모델주소(설계: dict) -> str:
    """Deployment의 설계에서 파드가 읽는 모델 주소(환경 변수 MODEL_URI)."""
    for c in 설계["spec"]["template"]["spec"]["containers"]:
        for e in c.get("env", []):
            if e.get("name") == "MODEL_URI":
                return e.get("value", "")
    return ""


def 고정버전(주소: str):
    """models:/bike-duration/3 이면 3. 별칭 주소(models:/bike-duration@champion)나 빈 글이면 None."""
    m = re.fullmatch(r"models:/[^/@]+/(\d+)", 주소 or "")
    return int(m.group(1)) if m else None


def 파드들() -> list:
    """요청을 받는 파드(레이블 app=bike-api). [{'이름', '버전'(번호나 None), '준비'(참·거짓), '상태', 'Deployment'}]"""
    코드, 글 = 쿠베("get", "pods", "-n", 네임스페이스, "-l", f"app={API}", "-o", "json", 시간=30)
    if 코드 != 0:
        raise 닿지않음((글.strip().splitlines() or [""])[-1][:200])
    결과 = []
    for p in json.loads(글).get("items", []):
        주소 = next((e.get("value", "") for c in p["spec"]["containers"] for e in c.get("env", []) if e.get("name") == "MODEL_URI"), "")
        준비 = all(c.get("ready") for c in p.get("status", {}).get("containerStatuses", [])) and bool(p.get("status", {}).get("containerStatuses"))
        꺼지는중 = bool(p["metadata"].get("deletionTimestamp"))
        상태 = "끝나는 중" if 꺼지는중 else ("준비됨" if 준비 else "준비 중")
        결과.append({"이름": p["metadata"]["name"], "버전": 고정버전(주소), "준비": 준비 and not 꺼지는중, "상태": 상태,
                   "Deployment": 새API if p["metadata"].get("labels", {}).get("track") == "new" else API})
    return sorted(결과, key=lambda x: x["이름"])


def 버전별파드표(파드목록: list) -> str:
    """'모델 버전, 파드 수, Deployment' 표. 준비된 파드만 센다."""
    묶음 = {}
    for p in 파드목록:
        if p["준비"]:
            열쇠 = (p["버전"] if p["버전"] is not None else "별칭으로 읽음", p["Deployment"])
            묶음[열쇠] = 묶음.get(열쇠, 0) + 1
    줄들 = [[버전, 수, 이름] for (버전, 이름), 수 in sorted(묶음.items(), key=lambda x: str(x[0][0]))]
    return 표(["모델 버전", "파드 수", "Deployment"], 줄들 or [["-", 0, "-"]], 오른쪽={0, 1})


def 차례로기다림(이름: str, 초=300) -> bool:
    """파드가 차례로 바뀌어 모두 준비될 때까지 기다린다. kubectl의 진행 줄이 화면에 그대로 나온다."""
    코드, _ = 쿠베("rollout", "status", f"deploy/{이름}", "-n", 네임스페이스, f"--timeout={초}s", 보이게=True, 시간=초 + 30)
    return 코드 == 0


def 연결확인():
    """파드가 실험 기록 서버와 저장소에 닿게 하는 연결(다섯째 날의 도구/클러스터연결.sh)이 풀려 있으면 다시 잇는다. 그 파일이 없으면 지나간다."""
    도구 = 킷 / "도구" / "클러스터연결.sh"
    if 도구.exists():
        subprocess.run(["bash", str(도구), "--조용히"], cwd=킷)


# ---------------------------------------------------------------- 승인 기록 파일
def 이름다듬기(이름: str) -> str:
    """표의 한 칸에 들어가게: 앞뒤 빈칸, 줄 바꿈, 세로줄, 꺾쇠를 뺀다."""
    return re.sub(r"[|<>\r\n\t]", "", 이름 or "").strip()[:30]


def 기록쓰기(때: str, 승인자: str, 모델: str, 전: int, 새: int, 기록: dict) -> str:
    줄 = (f"| {때} | {승인자} | {모델} | {전}에서 {으로(새)} | {분글(기록.get('판정_기준_분', '?'))} 넘게 | "
         f"{기록.get('판정_차이_분', '?')}분 | {기록.get('판정', '?')} |")
    if not 기록파일.exists():
        기록파일.write_text(기록머리, encoding="utf-8")
    with 기록파일.open("a", encoding="utf-8") as f:
        f.write(줄 + "\n")
    return 줄


def 기록줄들() -> list:
    """승인 기록 파일의 줄들(머리 둘은 뺀다)."""
    if not 기록파일.exists():
        return []
    return [줄 for 줄 in 기록파일.read_text(encoding="utf-8").splitlines() if 줄.startswith("| ") and not 줄.startswith("| 승인한 때")]
