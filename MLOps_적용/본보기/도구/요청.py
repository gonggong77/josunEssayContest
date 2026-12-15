"""예측 API에 요청을 보내고 응답을 보여 준다. make 요청, make 요청30 이 부른다.

  python 도구/요청.py --포트 30696                          요청 한 번: 보낸 값, 응답 코드, 예측, 답한 모델과 파드
  python 도구/요청.py --포트 30696 --바꾸기 기온_C:99        값 하나를 바꿔 보낸다(숫자가 아닌 글자도 된다: 기온_C:덥다)
  python 도구/요청.py --포트 30696 --빼기 기온_C             값 하나를 빼고 보낸다
  python 도구/요청.py --포트 30696 --경로 /predikt           주소의 경로를 바꿔 보낸다
  python 도구/요청.py --포트 30696 --횟수 30                 여러 번 보내고 한 줄씩 표로(코드, 걸린 시간, 예측, 앱 버전, 모델 버전, 파드)
  python 도구/요청.py --포트 30696 --횟수 20 --간격 0.5      요청 사이를 0.5초씩 띄운다

한 번 보낼 때는 늘 같은 값(아래 예시의 첫 줄)을 보낸다. 여러 번 보낼 때는 예시 세 줄에서 무작위로 고른다. 표준 라이브러리만 쓴다."""
import argparse
import concurrent.futures
import json
import random
import re
import time
import unicodedata
import urllib.error
import urllib.request

예시 = [
    {"주행거리_m": 2300, "직선거리_km": 1.3, "시": 8, "요일": 0, "기온_C": -2.0, "강수_mm": 0.0, "풍속_ms": 1.5, "습도_pct": 40},
    {"주행거리_m": 5200, "직선거리_km": 3.1, "시": 18, "요일": 4, "기온_C": 27.5, "강수_mm": 0.0, "풍속_ms": 2.1, "습도_pct": 70},
    {"주행거리_m": 900,  "직선거리_km": 0.6, "시": 13, "요일": 6, "기온_C": 12.0, "강수_mm": 1.5, "풍속_ms": 0.8, "습도_pct": 85},
]
연결실패 = "연결 실패"


def 고친값(몸: dict, 바꾸기: str, 빼기: str) -> dict:
    몸 = dict(몸)
    if 바꾸기:
        열, 구분, 새값 = 바꾸기.partition(":")
        if not 구분 or 열 not in 몸:
            raise SystemExit(f"바꾸기는 '열이름:값' 꼴로 씁니다. 예: 바꾸기=기온_C:99  (받은 값: {바꾸기}. 열이름은 {', '.join(몸)})")
        try:
            몸[열] = json.loads(새값)          # 99, -2.5 같은 숫자는 숫자로
        except ValueError:
            몸[열] = 새값                      # 그 밖은 글자 그대로
    if 빼기:
        if 빼기 not in 몸:
            raise SystemExit(f"빼기에는 열이름 하나를 씁니다. 예: 빼기=기온_C  (받은 값: {빼기}. 열이름은 {', '.join(몸)})")
        del 몸[빼기]
    return 몸


def 까닭글(응답) -> str:
    """오류 응답의 몸통에서 까닭을 한 줄로 뽑는다."""
    상세 = 응답.get("detail", 응답) if isinstance(응답, dict) else 응답
    if isinstance(상세, dict):
        return "  /  ".join(f"{누가}: {'; '.join(map(str, 무엇)) if isinstance(무엇, list) else 무엇}" for 누가, 무엇 in 상세.items())
    if isinstance(상세, list):
        return "; ".join(f"{'.'.join(str(x) for x in e.get('loc', []) if x != 'body')}: {e.get('msg', '')}" if isinstance(e, dict) else str(e) for e in 상세)
    return str(상세)


def 한번(주소: str, 몸: dict, i: int = 1, 시간제한: float = 30):
    요청 = urllib.request.Request(주소, data=json.dumps(몸, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
    t = time.time()
    try:
        with urllib.request.urlopen(요청, timeout=시간제한) as r:
            응답, 코드 = json.loads(r.read()), r.status
    except urllib.error.HTTPError as e:
        글 = e.read().decode(errors="replace")
        try:
            응답 = {"오류": 까닭글(json.loads(글))}
        except ValueError:
            응답 = {"오류": 글[:200]}
        코드 = e.code
    except Exception as e:  # noqa: BLE001  (연결 거부, 연결 끊김, 시간 초과)
        응답, 코드 = {"오류": re.sub(r"^\[Errno -?\d+\] ", "", str(getattr(e, "reason", e)))[:120]}, 연결실패
    return i, 코드, round((time.time() - t) * 1000), 응답


def 폭(글: str) -> int:
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in 글)


def 칸(글, 너비: int, 오른쪽=True) -> str:
    글 = str(글)
    빈 = " " * max(너비 - 폭(글), 0)
    return 빈 + 글 if 오른쪽 else 글 + 빈


def 한건보기(주소, 몸, 바꾼것, 결과):
    """요청 한 번의 결과를 줄마다 찍는다. 오류 응답이나 연결 실패여도 0을 돌려준다(응답을 보는 것이 이 도구의 일이라, make가 실패 줄을 찍지 않게)."""
    _, 코드, ms, 응답 = 결과
    print(f"보낸 곳: {주소}")
    print("보낸 값: " + ", ".join(f"{k} {v}" for k, v in 몸.items()) + (f"   ({바꾼것})" if 바꾼것 else ""))
    if 코드 == 연결실패:
        print(f"응답 코드: 없음({연결실패})")
        print(f"까닭: {응답['오류']}")
        return 0
    print(f"응답 코드: {코드}   (걸린 시간 {ms}ms)")
    if 코드 == 200:
        버전 = 응답.get("모델_버전")
        print(f"예측: {응답.get('소요시간_분', '-')}분")
        print(f"답한 모델: {응답.get('모델', '-')}" + (f"  (버전 {버전}, 실행 {응답.get('모델_실행') or '-'})" if 버전 else ""))
        print(f"답한 파드: {응답.get('파드', '-')}   (앱 버전 {응답.get('앱_버전', '-')})")
        return 0
    print(f"까닭: {응답.get('오류', '-')}")
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="예측 API에 요청을 보낸다")
    ap.add_argument("--포트", default="8000")
    ap.add_argument("--횟수", type=int, default=1)
    ap.add_argument("--간격", type=float, default=0, help="요청 사이에 쉬는 초(여러 번 보낼 때)")
    ap.add_argument("--동시", action="store_true", help="여러 번을 한꺼번에 보낸다")
    ap.add_argument("--바꾸기", default="", help="열이름:값  예: 기온_C:99")
    ap.add_argument("--빼기", default="", help="뺄 열이름  예: 기온_C")
    ap.add_argument("--경로", default="/predict")
    ap.add_argument("--주소", default="http://localhost", help="API 주소(포트 제외)")
    a = ap.parse_args()
    if not str(a.포트).isdigit():
        raise SystemExit(f"포트는 숫자입니다. 예: make 요청 포트=30696  (받은 값: {a.포트})")
    주소 = f"{a.주소}:{a.포트}/{a.경로.lstrip('/')}"
    바꾼것 = ", ".join(x for x in (f"바꾼 값: {a.바꾸기.partition(':')[0]}" if a.바꾸기 else "", f"뺀 값: {a.빼기}" if a.빼기 else "") if x)
    if a.횟수 <= 1:
        몸 = 고친값(예시[0], a.바꾸기, a.빼기)
        raise SystemExit(한건보기(주소, 몸, 바꾼것, 한번(주소, 몸)))

    def 몇번째(i):
        if a.간격 and not a.동시 and i > 1:
            time.sleep(a.간격)
        return 한번(주소, 고친값(random.choice(예시), a.바꾸기, a.빼기), i)

    print(f"{주소} 에 요청 {a.횟수}번을 보냅니다." + (f" 요청 사이는 {a.간격:g}초입니다." if a.간격 and not a.동시 else ""))
    print(f"{칸('번호', 4)} {칸('코드', 9)} {칸('ms', 6)}  {칸('예측(분)', 8)}  {칸('앱 버전', 7)}  {칸('모델 버전', 9)}  파드")
    앱별, 모델별, 코드별 = {}, {}, {}

    def 줄(결과):
        i, 코드, ms, 응답 = 결과
        앱, 모델 = 응답.get("앱_버전", "-"), 응답.get("모델_버전") or "-"
        print(f"{i:>4} {칸(코드, 9)} {ms:>6}  {칸(응답.get('소요시간_분', '-'), 8)}  {칸(앱, 7)}  {칸(모델, 9)}  {응답.get('파드', 응답.get('오류', '-'))}", flush=True)
        앱별[앱] = 앱별.get(앱, 0) + 1
        모델별[모델] = 모델별.get(모델, 0) + 1
        코드별[코드] = 코드별.get(코드, 0) + 1

    if a.동시:
        with concurrent.futures.ThreadPoolExecutor(a.횟수) as ex:
            for 결과 in ex.map(몇번째, range(1, a.횟수 + 1)):
                줄(결과)
    else:
        for i in range(1, a.횟수 + 1):
            줄(몇번째(i))
    성공 = 코드별.get(200, 0)

    def 세기(사전):
        return ", ".join(f"{k} {n}번" for k, n in sorted(사전.items(), key=lambda x: str(x[0])))

    print(f"요청 {a.횟수}번 가운데 성공(코드 200) {성공}번, 실패 {a.횟수 - 성공}번")
    print(f"응답 코드별: {세기(코드별)}")
    print(f"앱 버전별: {세기(앱별)}")
    print(f"모델 버전별: {세기(모델별)}")
