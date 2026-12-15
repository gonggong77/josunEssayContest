"""흐름 하나를 컨테이너에서 실행한다(다섯째 날). make 파이프라인 이름=따릉이_월별 달=2018-07 이 부른다.

  python 도구/파이프라인.py --이름 수요 --달 2018-08      파이프라인 이미지의 새 컨테이너에서 흐름을 한 번 돌린다
  python 도구/파이프라인.py --이름 수요 --달 2018-08 --고장 1      실습용 고장을 걸어 돌린다(잠깐, 1, 2, 3. 파이프라인/고장.py)
  python 도구/파이프라인.py --서버기다림                   Prefect 서버가 답할 때까지 기다린다(make 시작 스택=파이프라인)

컨테이너는 이 PC의 네트워크를 그대로 쓴다(--network host). 그래서 흐름이 localhost의 Prefect 서버(4200), 저장소(9000),
대시보드(3000)에 바로 닿는다. 표준 라이브러리만 쓴다."""
import argparse
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.request

이미지 = os.environ.get("PIPELINE_IMAGE", "localhost:5005/mlops-pipeline:2026.10")
서버 = "http://localhost:4200"
영문 = {"따릉이_월별": "trip", "따릉이_일별": "trip-day", "수요": "demand", "수요_일별": "demand-day", "문서색인": "index"}   # 컨테이너 이름은 영문만 된다


def 서버응답():
    try:
        with urllib.request.urlopen(f"{서버}/api/health", timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def 서버기다림(최대=90):
    t0 = time.time()
    while time.time() - t0 < 최대:
        if 서버응답():
            print(f"Prefect 서버가 답합니다({time.time() - t0:.0f}초 기다림). 화면: {서버}")
            return 0
        time.sleep(1)
    print(f"Prefect 서버가 {최대}초 안에 답하지 않았습니다. docker logs mlops-pipeline-prefect-1 로 기록을 봅니다.")
    return 1


def main():
    ap = argparse.ArgumentParser(description="흐름 하나를 컨테이너에서 실행한다")
    ap.add_argument("--이름", default="")
    ap.add_argument("--달", default="")
    ap.add_argument("--고장", default="")
    ap.add_argument("--서버기다림", action="store_true")
    a = ap.parse_args()
    if a.서버기다림:
        sys.exit(서버기다림())
    if not a.이름 or not a.달:
        sys.exit("이름과 달이 필요합니다. 예: make 파이프라인 이름=따릉이_월별 달=2018-07")
    if not re.fullmatch(r"\d{4}-\d{2}", a.달):
        sys.exit(f"달은 2018-07 처럼 씁니다(받은 값: {a.달})")
    if a.고장 and a.고장 not in ("잠깐", "1", "2", "3"):
        sys.exit(f"고장은 잠깐, 1, 2, 3 가운데 하나입니다(받은 값: {a.고장})")
    if a.고장 in ("1", "2", "3") and a.이름 != "수요":
        sys.exit("고장 1, 2, 3은 수요 흐름에 겁니다. 예: make 파이프라인 이름=수요 달=2018-08 고장=1")
    if not any(pathlib.Path("파이프라인", f).exists() for f in (f"{a.이름}.py", f"{a.이름}_흐름.py")):
        있는것 = ", ".join(sorted(p.stem.removesuffix("_흐름") for p in pathlib.Path("파이프라인").glob("*.py") if p.stem not in ("공용", "실행", "고장", "수요_단계")))
        sys.exit(f"'{a.이름}'이라는 흐름이 없습니다. 있는 흐름: {있는것}")
    if subprocess.run(["docker", "image", "inspect", 이미지], capture_output=True).returncode != 0:
        sys.exit(f"파이프라인 이미지({이미지})가 없습니다. 설치 폴더에서 bash 6_다섯째날_준비.sh 를 다시 실행합니다.")
    if not 서버응답():
        sys.exit("Prefect 서버(localhost:4200)가 답하지 않습니다. 먼저 make 시작 스택=파이프라인")
    컨테이너 = "flow-" + 영문.get(a.이름, "run")
    subprocess.run(["docker", "rm", "-f", 컨테이너], capture_output=True)
    명령 = ["docker", "run", "--rm", "--name", 컨테이너, "--network", "host", "-v", ".:/작업"]
    if a.고장:
        명령 += ["-e", f"PIPELINE_FAULT={a.고장}"]
    명령 += [이미지, "python", "파이프라인/실행.py", "--이름", a.이름, "--달", a.달]
    print("  " + " ".join(명령), flush=True)
    t0 = time.time()
    코드 = subprocess.run(명령).returncode
    print(f"명령을 친 뒤 끝날 때까지 {time.time() - t0:.1f}초 걸렸습니다(컨테이너를 띄우는 시간 포함).")
    sys.exit(코드)


if __name__ == "__main__":
    main()
