"""바탕 이미지(mlops-base)의 컨테이너에서 도구를 다시 실행한다. 여섯째 날의 재학습과 견주기가 쓴다(표준 라이브러리만).

왜 컨테이너인가: MLflow와 scikit-learn은 이 PC의 Ubuntu가 아니라 바탕 이미지에 들어 있다. 모델을 만든 판과 읽는 판이 같아야 한다.
컨테이너는 이 PC의 네트워크를 그대로 쓴다(--network host). 그래서 localhost의 실험 기록 서버(5000)와 저장소(9000)에 바로 닿는다.
다섯째 날의 도구/실험.py 와 같은 방식이다.

도구의 맨 위에서 이렇게 부른다(컨테이너 안이면 그냥 돌아오고, 밖이면 같은 명령을 컨테이너에서 실행한 뒤 그 종료 코드로 끝난다):
    from 바탕에서 import 다시띄우기
    다시띄우기("retrain")"""
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

킷 = pathlib.Path(__file__).resolve().parent.parent
이미지 = os.environ.get("BASE_IMAGE", "localhost:5005/mlops-base:2026.10")
서버 = os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000")
넘길것 = ("MLFLOW_TRACKING_URI", "MLFLOW_S3_ENDPOINT_URL", "AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY", "LOGNAME", "REGISTERED_MODEL")


def 서버응답() -> bool:
    try:
        with urllib.request.urlopen(f"{서버}/health", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def 다시띄우기(컨테이너: str):
    """컨테이너: 컨테이너 이름(영문만 된다). 대시보드의 컨테이너 줄에 이 이름으로 보인다."""
    if os.environ.get("MLOPS_IN_BASE") == "1":
        return
    도구 = pathlib.Path(sys.argv[0]).resolve()
    os.chdir(킷)                                   # 어느 폴더에서 불러도 실습 킷 폴더를 컨테이너에 잇는다
    if os.environ.get("MLOPS_DRY") != "1":
        if subprocess.run(["docker", "image", "inspect", 이미지], capture_output=True).returncode != 0:
            sys.exit(f"바탕 이미지({이미지})가 없습니다. 설치 폴더에서 bash 3_둘째날_준비.sh 를 다시 실행합니다.")
        if not 서버응답():
            sys.exit(f"실험 기록 서버({서버})가 답하지 않습니다. 먼저 make 시작 스택=공용 을 치고 30초쯤 기다립니다.")
    환경 = dict(os.environ)
    환경.setdefault("MLFLOW_TRACKING_URI", 서버)
    환경.setdefault("MLFLOW_S3_ENDPOINT_URL", "http://localhost:9000")
    환경.setdefault("AWS_ACCESS_KEY_ID", "mlops")
    환경.setdefault("AWS_SECRET_ACCESS_KEY", "mlops2026")
    이니셜 = 킷 / ".이니셜"
    환경["LOGNAME"] = (이니셜.read_text(encoding="utf-8").strip() if 이니셜.exists() else "") or "me"      # 기록 화면의 User 칸에 내 이니셜이 남는다
    명령 = ["docker", "run", "--rm", "--name", 컨테이너, "--network", "host", "-v", ".:/작업", "-w", "/작업",
            "-e", "MLOPS_IN_BASE=1", "-e", "PYTHONDONTWRITEBYTECODE=1", "-e", "MLFLOW_DISABLE_AGENT_HINT=1"]
    for 이름 in 넘길것:
        if 환경.get(이름):
            명령 += ["-e", 이름]
    명령 += [이미지, "python", str(도구.relative_to(킷)), *sys.argv[1:]]
    if os.environ.get("MLOPS_DRY") == "1":         # 돌리지 않고 명령만 본다(강사용)
        print(" ".join(명령))
        sys.exit(0)
    subprocess.run(["docker", "rm", "-f", 컨테이너], capture_output=True)
    t0 = time.time()
    코드 = subprocess.run(명령, env=환경).returncode
    if 코드 == 0:
        print(f"명령을 친 뒤 끝날 때까지 {time.time() - t0:.1f}초 걸렸습니다(컨테이너를 띄우는 시간 포함).")
    sys.exit(코드)
