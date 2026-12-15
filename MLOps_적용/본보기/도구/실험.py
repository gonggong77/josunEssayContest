"""실험 기록과 모델 레지스트리의 일을 바탕 이미지의 컨테이너에서 실행한다(다섯째 날 오후). make 실험, 실험목록, 등록, 별칭, 모델목록, 예측 이 부른다.

  python 도구/실험.py 학습 --이름표 첫실험              컨테이너에서 python src/학습.py --이름표 첫실험
  python 도구/실험.py 학습 --이름표 깊이3 --최대깊이 3    값 하나를 명령에서 바꿔 한 번
  python 도구/실험.py 목록                             컨테이너에서 python 도구/실험목록.py
  python 도구/실험.py 등록                             컨테이너에서 python 도구/등록.py --올리기        (오차가 가장 작은 실행을 올린다)
  python 도구/실험.py 등록 --실행 2                     컨테이너에서 python 도구/등록.py --올리기 --실행 2 (목록의 차례 2번. 실행 번호 앞 여덟 자도 된다)
  python 도구/실험.py 별칭                             컨테이너에서 python 도구/등록.py --별칭 champion  (올린 버전 가운데 오차가 가장 작은 버전에)
  python 도구/실험.py 별칭 --버전 2                     컨테이너에서 python 도구/등록.py --별칭 champion --버전 2
  python 도구/실험.py 모델목록                          컨테이너에서 python 도구/등록.py --목록
  python 도구/실험.py 예측                             컨테이너에서 python src/예측.py

왜 컨테이너인가: MLflow와 scikit-learn은 이 PC의 Ubuntu가 아니라 바탕 이미지(mlops-base)에 들어 있다. 모델을 만든 판과 읽는 판이 같아야 한다.
컨테이너는 이 PC의 네트워크를 그대로 쓴다(--network host). 그래서 localhost의 실험 기록 서버(5000)와 저장소(9000)에 바로 닿는다.
표준 라이브러리만 쓴다."""
import os
import pathlib
import subprocess
import sys
import time
import urllib.request

이미지 = os.environ.get("BASE_IMAGE", "localhost:5005/mlops-base:2026.10")
서버 = os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000")
# 일 이름: (컨테이너 이름(영문만 된다), 컨테이너 안에서 돌릴 명령, 끝난 뒤 걸린 시간을 찍을지)
일들 = {
    "학습": ("exp-train", ["python", "src/학습.py"], True),
    "목록": ("exp-list", ["python", "도구/실험목록.py"], False),
    "등록": ("exp-register", ["python", "도구/등록.py", "--올리기"], False),
    "별칭": ("exp-alias", ["python", "도구/등록.py"], False),
    "모델목록": ("exp-models", ["python", "도구/등록.py", "--목록"], False),
    "예측": ("exp-predict", ["python", "src/예측.py"], False),
}


def 서버응답() -> bool:
    try:
        with urllib.request.urlopen(f"{서버}/health", timeout=3) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def 값(인자들: list, 이름: str):
    """--이름 값 꼴에서 값을 찾는다(없으면 None)."""
    for i, x in enumerate(인자들):
        if x == 이름 and i + 1 < len(인자들):
            return 인자들[i + 1]
        if x.startswith(이름 + "="):
            return x.split("=", 1)[1]
    return None


def main():
    if len(sys.argv) < 2 or sys.argv[1] not in 일들:
        sys.exit("할 일을 하나 고릅니다: " + ", ".join(일들) + "   예: make 실험 이름표=첫실험")
    일, 나머지 = sys.argv[1], sys.argv[2:]
    컨테이너, 안명령, 시간찍기 = 일들[일]
    # 컨테이너를 띄우기 전에 볼 수 있는 잘못은 여기서 바로 알린다(띄우는 데 몇 초가 든다)
    if 일 == "별칭":
        버전 = 값(나머지, "--버전")
        if 버전 is not None and not 버전.strip().isdigit():
            sys.exit(f"버전은 숫자입니다. 예: make 별칭 버전=1  (받은 값: {버전}. 번호는 make 모델목록 의 '버전' 칸)")
        if 값(나머지, "--별칭") is None:
            나머지 = ["--별칭", "champion", *나머지]
    if not pathlib.Path("src/학습.py").exists() or not pathlib.Path("params.yaml").exists():
        sys.exit("실습 킷 폴더(홈 폴더의 mlops)에서 실행합니다. Ubuntu 창을 새로 열면 그 폴더에서 시작합니다.")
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
    이니셜 = pathlib.Path(".이니셜")
    환경["LOGNAME"] = (이니셜.read_text(encoding="utf-8").strip() if 이니셜.exists() else "") or "me"      # 기록 화면의 User 칸에 내 이니셜이 남는다
    명령 = ["docker", "run", "--rm", "--name", 컨테이너, "--network", "host", "-v", ".:/작업",
            "-e", "MLFLOW_TRACKING_URI", "-e", "MLFLOW_S3_ENDPOINT_URL", "-e", "AWS_ACCESS_KEY_ID", "-e", "AWS_SECRET_ACCESS_KEY",
            "-e", "LOGNAME", "-e", "MODEL_URI", "-e", "MLFLOW_DISABLE_AGENT_HINT=1",
            "-e", "MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR=false",      # 모델 파일을 받을 때의 영어 진행 막대(Downloading artifacts …)를 찍지 않는다
            이미지, *안명령, *나머지]
    if os.environ.get("MLOPS_DRY") == "1":            # 돌리지 않고 명령만 본다(강사용)
        print(" ".join(명령))
        return
    subprocess.run(["docker", "rm", "-f", 컨테이너], capture_output=True)
    print(f"  컨테이너 {컨테이너}(이미지 {이미지.rsplit('/', 1)[-1]})에서 실행합니다: {' '.join([*안명령, *나머지])}", flush=True)
    t0 = time.time()
    코드 = subprocess.run(명령, env=환경).returncode
    if 시간찍기 and 코드 == 0:
        print(f"명령을 친 뒤 끝날 때까지 {time.time() - t0:.1f}초 걸렸습니다(컨테이너를 띄우는 시간 포함).")
    sys.exit(코드)


if __name__ == "__main__":
    main()
