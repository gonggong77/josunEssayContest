"""활동 표시: make 명령을 친 구간을 인프라 대시보드 그래프 위에 색 띠(구간 주석)로 남긴다.

  python 도구/표시.py --이름 실험 --단계 학습 -- make _실험     # 감싼 명령을 실행하고, 시작~끝을 띠 하나로
  python 도구/표시.py --내용 "컨테이너 열 개 띄움"              # 지금 시각에 표시 하나 (make 표시)
  python 도구/표시.py --내용 "오늘 최고" --시각 14:20           # 오늘 지난 시각에 표시 (한국 시간)

- 띠의 색은 단계 꼬리표로 정해진다: 인프라(회색) 데이터 보관(파랑) 파이프라인(청록) 학습(보라) 서빙(주황) 감시·개선(빨강).
- Grafana에 닿지 않아도 감싼 명령은 그대로 돌고, 그 종료 코드를 그대로 돌려준다. 표시 실패가 수업을 멈추지 않게 하기 위해서다.
- 표준 라이브러리만 쓴다. 어느 파이썬에서든, 컨테이너 안에서도 돈다.
"""
import base64
import datetime
import json
import os
import subprocess
import sys
import time
import urllib.request

GRAFANA = os.environ.get("GRAFANA_URL", "http://localhost:3000")
계정 = os.environ.get("GRAFANA_USER", "admin") + ":" + os.environ.get("GRAFANA_PASSWORD", "admin")
단계들 = {"인프라", "데이터 보관", "파이프라인", "학습", "서빙", "감시·개선"}


def 보내기(내용: dict) -> bool:
    요청 = urllib.request.Request(f"{GRAFANA}/api/annotations", data=json.dumps(내용).encode(), method="POST",
                                headers={"Content-Type": "application/json",
                                         "Authorization": "Basic " + base64.b64encode(계정.encode()).decode()})
    try:
        with urllib.request.urlopen(요청, timeout=2) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def 걸린시간(초: float) -> str:
    if 초 < 60:
        return f"{초:.1f}초"
    분, 나머지 = divmod(int(round(초)), 60)
    return f"{분}분 {나머지}초" if 분 < 60 else f"{분 // 60}시간 {분 % 60}분"


def 감싸기(이름: str, 단계: str, 명령: list[str]) -> int:
    시작 = time.time()
    try:
        코드 = subprocess.run(명령).returncode
        결과 = "성공" if 코드 == 0 else f"실패(종료 코드 {코드})"
    except KeyboardInterrupt:
        코드, 결과 = 130, "중단(Ctrl+C)"
    끝 = time.time()
    if not 보내기({"time": int(시작 * 1000), "timeEnd": int(끝 * 1000), "tags": [단계],
                 "text": f"{이름} · {걸린시간(끝 - 시작)} · {결과}"}):
        print("\033[90m(대시보드 표시는 남기지 못했습니다. 관측 스택이 꺼져 있으면 make 시작)\033[0m", file=sys.stderr)
    return 코드


def 점_표시(내용: str, 시각: str = "") -> int:
    서울 = datetime.timezone(datetime.timedelta(hours=9))   # 교실과 대시보드는 한국 시간(KST)
    언제 = datetime.datetime.now(서울)
    if 시각:
        try:
            h, m, *s = (int(x) for x in 시각.split(":"))
            언제 = 언제.replace(hour=h, minute=m, second=s[0] if s else 0, microsecond=0)
        except ValueError:
            print(f"시각은 14:20 처럼 씁니다(받은 값: {시각})")
            return 2
    if 보내기({"time": int(언제.timestamp() * 1000), "tags": ["직접 표시"], "text": 내용}):
        print(f"표시했습니다: {언제:%H:%M:%S} {내용}")
        return 0
    print("표시하지 못했습니다. 관측 스택이 켜져 있는지 확인하세요: make 시작")
    return 1


if __name__ == "__main__":
    인자 = sys.argv[1:]
    명령 = []
    if "--" in 인자:
        i = 인자.index("--")
        인자, 명령 = 인자[:i], 인자[i + 1:]
    값 = dict(zip(인자[::2], 인자[1::2]))
    if "--내용" in 값:
        sys.exit(점_표시(값["--내용"].strip() or "표시", 값.get("--시각", "")))
    if not 명령:
        print(__doc__)
        sys.exit(2)
    단계 = 값.get("--단계", "인프라")
    if 단계 not in 단계들:
        단계 = "인프라"
    sys.exit(감싸기(값.get("--이름", " ".join(명령)), 단계, 명령))
