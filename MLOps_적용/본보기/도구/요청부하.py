"""요청 부하: 예측 API에 요청 여러 개를 정해진 시간 동안 동시에 보내고, 보낸 쪽에서 응답 시간을 잰다.  make 요청부하

  make 요청부하 포트=30696 동시=4 시간=30             소요시간 예측 API(bike-api)에 요청 4개씩 30초 동안
  make 요청부하 포트=8010 종류=수요 동시=4 시간=30     수요 API(demand-api)

- '동시=4'는 요청 4개를 함께 보내고, 응답이 오는 대로 곧바로 다음 요청을 보낸다는 뜻이다. 늘 4개가 응답을 기다리고 있다.
- 요청에 넣는 값은 도구/요청예시/<종류>.json(40건)에서 무작위로 고른다.
- 응답 시간은 서버가 아니라 요청을 보낸 쪽에서 잰 값이다(보낸 때부터 답을 받은 때까지).
- 1초마다 지금까지 센 요청 수와 응답 시간 분포를 관측 스택의 Pushgateway(9091)에 보낸다. 인프라 대시보드의 서비스 줄이 이 값을 그린다.
- 끝나면 초당 요청, p50·p95·p99, 오류율, 버전별 응답 수를 표로 보인다. 버전은 응답에 적힌 모델 버전이다(없으면 이미지의 앱 버전).
- 표준 라이브러리만 쓴다.
"""
import argparse
import json
import pathlib
import random
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.request

경계 = [0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10]   # 응답 시간을 나눠 세는 구간(초)
영문 = {"소요시간": "duration", "수요": "demand"}
연결실패 = "연결 실패"


class 기록:
    """요청을 보내는 스레드들이 함께 쓰는 기록. 요청 하나마다 (버전, 응답 코드, 걸린 초)를 적는다."""

    def __init__(self):
        self.잠금 = threading.Lock()
        self.수 = {}            # (버전, 코드) → 요청 수
        self.칸 = [0] * (len(경계) + 1)
        self.합 = 0.0
        self.전부 = []

    def 적기(self, 버전, 코드, 초):
        with self.잠금:
            self.수[(버전, 코드)] = self.수.get((버전, 코드), 0) + 1
            self.칸[next((i for i, b in enumerate(경계) if 초 <= b), len(경계))] += 1
            self.합 += 초
            self.전부.append(초)

    def 지표(self, 대상, 동시):
        """Prometheus가 읽는 글 꼴. 지표 이름은 대시보드의 서비스 줄이 쓰는 이름 그대로다."""
        with self.잠금:
            줄 = ["# TYPE guest_requests_total counter"]
            줄 += [f'guest_requests_total{{target="{대상}",version="{v}",code="{c}"}} {n}' for (v, c), n in self.수.items()]
            줄.append("# TYPE guest_latency_seconds histogram")
            누적 = 0
            for b, n in zip(경계 + ["+Inf"], self.칸):
                누적 += n
                줄.append(f'guest_latency_seconds_bucket{{target="{대상}",le="{b}"}} {누적}')
            줄.append(f'guest_latency_seconds_sum{{target="{대상}"}} {self.합}')
            줄.append(f'guest_latency_seconds_count{{target="{대상}"}} {누적}')
            줄.append("# TYPE guest_concurrency gauge")
            줄.append(f'guest_concurrency{{target="{대상}"}} {동시}')
        return "\n".join(줄) + "\n"


def 보내두기(수집기, 묶음이름, 본문):
    """Pushgateway에 지금까지의 값을 보낸다. 닿지 않아도 요청 보내기는 계속한다."""
    try:
        요청 = urllib.request.Request(f"{수집기}/metrics/job/guest/instance/{묶음이름}", data=본문.encode(), method="PUT",
                                    headers={"Content-Type": "text/plain; version=0.0.4"})
        urllib.request.urlopen(요청, timeout=1).close()
        return True
    except Exception:  # noqa: BLE001
        return False


def 버전읽기(응답):
    """응답에 적힌 모델 버전(예: '모델 버전 2'). 모델 버전이 없으면 이미지의 앱 버전(예: 'v1')."""
    if not isinstance(응답, dict):
        return "-"
    if 응답.get("모델_버전"):
        return f"모델 버전 {응답['모델_버전']}"
    return str(응답.get("앱_버전", "-"))


def 보내기(주소, 예시, 끝, 적는곳):
    while time.time() < 끝:
        몸 = json.dumps(random.choice(예시), ensure_ascii=False).encode()
        요청 = urllib.request.Request(f"{주소}/predict", data=몸, headers={"Content-Type": "application/json"})
        시작 = time.perf_counter()
        버전 = "-"
        try:
            with urllib.request.urlopen(요청, timeout=30) as r:
                코드 = str(r.status)
                버전 = 버전읽기(json.loads(r.read()))
        except urllib.error.HTTPError as e:
            코드 = str(e.code)
        except Exception:  # noqa: BLE001  (연결 거부, 연결 끊김, 시간 초과)
            코드 = 연결실패
            time.sleep(0.2)
        적는곳.적기(버전, 코드, time.perf_counter() - 시작)


def 백분위(값들, p):
    """짧은 순으로 세웠을 때 100개 가운데 p번째 값."""
    if not 값들:
        return float("nan")
    s = sorted(값들)
    return s[min(len(s) - 1, int(round(p / 100 * (len(s) - 1))))]


def 폭(글):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(글))


def 칸(글, 너비):
    return " " * max(너비 - 폭(글), 0) + str(글)


def 세기(사전):
    return ", ".join(f"{'응답 없음' if k == '-' else k} {n:,}건" for k, n in sorted(사전.items()))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="요청 부하")
    ap.add_argument("--포트", default="8000")
    ap.add_argument("--종류", default="소요시간")
    ap.add_argument("--동시", default="4", help="동시에 보내는 요청 수")
    ap.add_argument("--시간", default="30", help="초")
    ap.add_argument("--주소", default="http://localhost", help="API 주소(포트 제외)")
    ap.add_argument("--수집기", default="http://localhost:9091", help="관측 스택의 Pushgateway 주소")
    a = ap.parse_args()
    if a.종류 not in 영문:
        sys.exit(f"종류는 {', '.join(영문)} 가운데 하나입니다(받은 값: {a.종류})")
    if not str(a.포트).isdigit():
        sys.exit(f"포트는 숫자입니다. 예: make 요청부하 포트=30696 동시=4 시간=30  (받은 값: {a.포트})")
    try:
        동시, 초 = int(a.동시), float(a.시간)
    except ValueError:
        sys.exit(f"동시와 시간은 숫자입니다. 예: make 요청부하 포트=30696 동시=4 시간=30  (받은 값: 동시 {a.동시}, 시간 {a.시간})")
    if not 1 <= 동시 <= 200:
        sys.exit(f"동시는 1부터 200까지입니다(받은 값: {동시})")
    if not 1 <= 초 <= 600:
        sys.exit(f"시간은 1초부터 600초까지입니다(받은 값: {a.시간})")

    예시 = json.loads((pathlib.Path(__file__).parent / "요청예시" / f"{a.종류}.json").read_text(encoding="utf-8"))
    주소 = f"{a.주소}:{a.포트}"
    대상 = f"{a.종류} :{a.포트}"
    묶음이름 = f"{영문[a.종류]}-{a.포트}"
    적는곳 = 기록()
    끝 = time.time() + 초
    print(f"요청 {동시}개를 동시에 {초:.0f}초 동안 {주소}/predict 에 보냅니다.")
    스레드들 = [threading.Thread(target=보내기, args=(주소, 예시, 끝, 적는곳), daemon=True) for _ in range(동시)]
    for t in 스레드들:
        t.start()
    닿음 = True
    시작 = time.time()
    while any(t.is_alive() for t in 스레드들):
        time.sleep(1)
        닿음 = 보내두기(a.수집기, 묶음이름, 적는곳.지표(대상, 동시))
        print(f"\r  {time.time() - 시작:4.0f}초  요청 {len(적는곳.전부):6,}건", end="", flush=True)
    보내두기(a.수집기, 묶음이름, 적는곳.지표(대상, 0))
    걸린 = time.time() - 시작
    print()

    전부 = 적는곳.전부   # 실패한 요청도 보낸 쪽이 기다린 시간이라 응답 시간에 함께 센다
    버전별, 코드별 = {}, {}
    for (v, c), n in 적는곳.수.items():
        버전별[v] = 버전별.get(v, 0) + n
        코드별[c] = 코드별.get(c, 0) + n
    오류 = sum(n for c, n in 코드별.items() if not c.startswith("2"))
    머리 = ["초당 요청", "p50(ms)", "p95(ms)", "p99(ms)", "오류율"]
    값 = [f"{len(전부) / 걸린:.1f}", f"{백분위(전부, 50) * 1000:.0f}", f"{백분위(전부, 95) * 1000:.0f}", f"{백분위(전부, 99) * 1000:.0f}",
         f"{100 * 오류 / max(len(전부), 1):.1f}%"]
    print()
    print("  ".join(칸(x, 10) for x in 머리))
    print("  ".join(칸(x, 10) for x in 값))
    print(f"보낸 요청 {len(전부):,}건. p95는 응답 시간을 짧은 순으로 세웠을 때 100건 가운데 95번째 값입니다.")
    print(f"버전별 응답 수: {세기(버전별)}")
    print(f"응답 코드별: {세기(코드별)}")
    if 코드별.get(연결실패, 0) == len(전부):
        print(f"요청이 한 번도 닿지 않았습니다. 포트 번호({a.포트})가 맞는지, 예측 API가 떠 있는지 확인합니다.")
    if not 닿음:
        print("(Pushgateway에 닿지 않아 대시보드의 서비스 줄에는 그려지지 않았습니다. 관측 스택이 켜져 있는지 확인합니다: make 시작)")
