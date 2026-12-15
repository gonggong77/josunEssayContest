"""요청 부하(주제 21): 훈장님 대화 턴을 정해진 시간 동안 동시에 보내고, 보낸 쪽에서 응답 시간을 잰다.  make 요청부하
수업 킷 도구/요청부하.py를 우리 앱에 맞춰 고쳐 씀(지표 이름·Pushgateway·표의 꼴은 그대로).

  make 요청부하 동시=4 시간=30              그림자(18000, 이력 DB 복사본)에
  make 요청부하 포트=8000 동시=2 시간=30    서비스에 직접(진짜 이력 DB에 시험 제출이 남는다)

- 요청 하나 = 학생 말 한 번 → 훈장님(hunjang-lora, vLLM) 답 한 번. 평가 JSON을 넣어 제출하므로 평가기·Claude·바른 API는 부르지 않는다(돈 안 듦).
- 스레드마다 수업을 하나 열고(제출 → 서당 시작) 학생 말을 다섯 번 보낸 뒤 나가고, 다시 연다. 수업 시작도 한 턴이라 함께 센다.
- '동시=4'는 늘 4개의 대화가 답을 기다린다는 뜻. vLLM은 --max-num-seqs 8이라 8을 넘기면 대기열이 생긴다.
- 1초마다 Pushgateway(노트북 9091)에 보낸다 → 인프라 대시보드 ⑤ 서비스 줄. 표준 라이브러리만 쓴다.
"""
import argparse
import json
import pathlib
import random
import threading
import time
import unicodedata
import urllib.error
import urllib.request

경계 = [0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10, 20, 40]   # 응답 시간을 나눠 세는 구간(초). LLM이라 수업 킷보다 넓게
연결실패 = "연결 실패"
ROOT = pathlib.Path(__file__).resolve().parent.parent
예시평가 = json.loads((ROOT / "hyeonkyeong" / "평가JSON예시.json").read_text(encoding="utf-8"))
글들 = [
    ("학교에서 교복을 꼭 입어야 하는가?", "나는 교복 자율화에 찬성한다. 교복은 학생의 개성을 막는다. 또한 교복은 값이 비싸서 가정에 부담이 된다. "
     "어떤 사람들은 교복이 차이를 줄여 준다고 말한다. 하지만 학교 규칙으로 지나친 옷차림은 막을 수 있다. 그러므로 교복은 자율로 정해야 한다."),
    ("청소년의 스마트폰 사용을 법으로 제한해야 하는가?", "나는 법으로 제한하는 것에 반대한다. 스마트폰은 공부에도 쓰인다. "
     "법으로 막으면 스스로 조절하는 힘을 기를 수 없다. 물론 너무 오래 쓰면 잠이 줄어든다. 그래서 가정과 학교가 함께 약속을 정하는 것이 낫다."),
]
학생말 = ["잘 모르겠어요. 어디가 틀렸나요?", "네, 해 볼게요.", "그 부분을 고치면 어떻게 되나요?", "음... 이렇게 쓰면 될까요? 교복은 개성을 막는다.",
          "예시를 하나 더 들어 주세요.", "알겠습니다. 다음으로 가요.", "왜 그게 부족한가요?"]


class 기록:
    def __init__(self):
        self.잠금 = threading.Lock()
        self.수, self.칸, self.합, self.전부 = {}, [0] * (len(경계) + 1), 0.0, []

    def 적기(self, 버전, 코드, 초):
        with self.잠금:
            self.수[(버전, 코드)] = self.수.get((버전, 코드), 0) + 1
            self.칸[next((i for i, b in enumerate(경계) if 초 <= b), len(경계))] += 1
            self.합 += 초
            self.전부.append(초)

    def 지표(self, 대상, 동시):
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
    try:
        요청 = urllib.request.Request(f"{수집기}/metrics/job/guest/instance/{묶음이름}", data=본문.encode(), method="PUT",
                                    headers={"Content-Type": "text/plain; version=0.0.4"})
        urllib.request.urlopen(요청, timeout=1).close()
        return True
    except Exception:  # noqa: BLE001
        return False


def 부름(주소, 경로, 몸, 시간=120):
    """(코드, 응답 JSON, 판 이름, 걸린 초). 판 이름은 응답 머리의 X-Hunjang-Version."""
    요청 = urllib.request.Request(주소 + 경로, data=json.dumps(몸, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
    시작 = time.perf_counter()
    try:
        with urllib.request.urlopen(요청, timeout=시간) as r:
            return str(r.status), json.loads(r.read()), r.headers.get("X-Hunjang-Version", "-"), time.perf_counter() - 시작
    except urllib.error.HTTPError as e:
        return str(e.code), None, e.headers.get("X-Hunjang-Version", "-"), time.perf_counter() - 시작
    except Exception:  # noqa: BLE001
        time.sleep(0.2)
        return 연결실패, None, "-", time.perf_counter() - 시작


def 보내기(주소, 번호, 끝, 적는곳, 태그):
    while time.time() < 끝:
        논제, 글 = random.choice(글들)
        코드, sub, _, _ = 부름(주소, "/submissions", {"student_id": f"stu_load_{time.strftime('%m%d')}_{번호}", "source": "seodang",
                                                  "input_method": "typed", "topic": {"id": "load", "text": 논제}, "text": 글,
                                                  "eval_json": 예시평가})
        if not sub:
            적는곳.적기("-", 코드, 0.0)
            continue
        코드, s, 판, 초 = 부름(주소, "/seodang/sessions", {"submission_id": sub["submission_id"]})
        적는곳.적기(f"{판} {태그}", 코드, 초)
        if not s:
            continue
        for _ in range(5):
            if time.time() >= 끝:
                break
            코드, r, 판, 초 = 부름(주소, f"/seodang/sessions/{s['session_id']}/messages", {"text": random.choice(학생말)})
            적는곳.적기(f"{판} {태그}", 코드, 초)
            if r and (r.get("ui") or {}).get("mode") in ("ended", "revise", "reevaluated"):
                break
        부름(주소, f"/seodang/sessions/{s['session_id']}/leave", {})


def 백분위(값들, p):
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
    ap.add_argument("--포트", default="18000")
    ap.add_argument("--동시", default="4")
    ap.add_argument("--시간", default="30")
    ap.add_argument("--주소", default="http://210.94.172.166")
    ap.add_argument("--수집기", default="http://localhost:9091")
    a = ap.parse_args()
    동시, 초 = int(a.동시), float(a.시간)
    if not 1 <= 동시 <= 32:
        raise SystemExit(f"멈춤: 동시는 1부터 32까지입니다(받은 값: {동시}). GPU 한 장을 서비스와 나눠 쓰므로 크게 잡지 않습니다.")
    if not 1 <= 초 <= 300:
        raise SystemExit(f"멈춤: 시간은 1초부터 300초까지입니다(받은 값: {a.시간})")
    주소 = f"{a.주소}:{a.포트}"
    try:
        with urllib.request.urlopen(f"{주소}/version", timeout=5) as r:
            태그 = json.loads(r.read()).get("image_tag") or "nohup"
    except Exception:  # noqa: BLE001
        hint = "make 그림자 로 18000을 먼저 띄우세요." if a.포트 == "18000" else "make 서버상태 로 서비스를 보세요."
        raise SystemExit(f"멈춤: {주소}에 닿지 않습니다. {hint}")
    대상 = f"훈장님 :{a.포트}"
    묶음이름 = f"hunjang-{a.포트}"
    적는곳 = 기록()
    끝 = time.time() + 초
    print(f"대화 {동시}개를 동시에 {초:.0f}초 동안 {주소} 훈장님(이미지 {태그})에 보냅니다.")
    스레드들 = [threading.Thread(target=보내기, args=(주소, i, 끝, 적는곳, 태그), daemon=True) for i in range(동시)]
    for t in 스레드들:
        t.start()
    닿음, 시작 = True, time.time()
    while any(t.is_alive() for t in 스레드들):
        time.sleep(1)
        닿음 = 보내두기(a.수집기, 묶음이름, 적는곳.지표(대상, 동시))
        print(f"\r  {time.time() - 시작:4.0f}초  턴 {len(적는곳.전부):5,}건", end="", flush=True)
    보내두기(a.수집기, 묶음이름, 적는곳.지표(대상, 0))
    걸린 = time.time() - 시작
    print()
    전부 = 적는곳.전부
    버전별, 코드별 = {}, {}
    for (v, c), n in 적는곳.수.items():
        버전별[v] = 버전별.get(v, 0) + n
        코드별[c] = 코드별.get(c, 0) + n
    오류 = sum(n for c, n in 코드별.items() if not c.startswith("2"))
    머리 = ["초당 턴", "p50(ms)", "p95(ms)", "p99(ms)", "오류율"]
    값 = [f"{len(전부) / 걸린:.2f}", f"{백분위(전부, 50) * 1000:.0f}", f"{백분위(전부, 95) * 1000:.0f}", f"{백분위(전부, 99) * 1000:.0f}",
         f"{100 * 오류 / max(len(전부), 1):.1f}%"]
    print()
    print("  ".join(칸(x, 10) for x in 머리))
    print("  ".join(칸(x, 10) for x in 값))
    print(f"턴 {len(전부):,}건(수업 시작 포함). p95는 짧은 순으로 세웠을 때 100건 가운데 95번째 값입니다.")
    print(f"판·이미지별: {세기(버전별)}")
    print(f"응답 코드별: {세기(코드별)}")
    if not 닿음:
        print("(Pushgateway에 닿지 않아 대시보드에는 그려지지 않았습니다. 노트북에서 make -C ~/mlops 시작)")
