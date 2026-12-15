"""계보: 지금 나가는 예측 하나에서 거슬러 올라가 번호 다섯 개를 찾는다. make 계보 포트=30696 이 부른다.

  예측 한 건(요청을 한 번 보낸다)
    1. 모델 버전      응답에 적혀 있다
    2. 실행 번호      모델 레지스트리의 그 버전에 적혀 있다
    3. 데이터 번호    실험 기록의 그 실행에 적혀 있다(학습에 쓴 파일의 번호)
    4. 이미지 태그    답한 파드의 이미지 이름 끝에 있다
    5. 승인 기록      모델 레지스트리의 그 버전과 승인기록.md 에 남아 있다(누가, 언제)
찾지 못한 번호는 '없음'으로 적고 까닭을 옆에 붙인다. 바꾸는 것은 없다(읽기만 한다).
이 PC의 Ubuntu에서 바로 돈다(표준 라이브러리만)."""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 개선_공용 as G  # noqa: E402

# 요청에 실어 보내는 값(다섯째 날 make 요청 이 보내는 것과 같은 한 줄)
보낼값 = {"주행거리_m": 2300, "직선거리_km": 1.3, "시": 8, "요일": 0, "기온_C": -2.0, "강수_mm": 0.0, "풍속_ms": 1.5, "습도_pct": 40}


def 요청(주소: str):
    """(응답 코드, 응답). 닿지 않으면 (None, 까닭)."""
    req = urllib.request.Request(주소, data=json.dumps(보낼값, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")[:200]
    except Exception as e:  # noqa: BLE001
        return None, re.sub(r"^\[Errno -?\d+\] ", "", str(getattr(e, "reason", e)))[:120]


def 이미지찾기(파드: str):
    """답한 파드의 이미지 이름. 못 찾으면 빈 글."""
    try:
        코드, 글 = G.쿠베("get", "pod", 파드, "-n", G.네임스페이스, "-o", "jsonpath={.spec.containers[0].image}", 시간=20)
    except G.닿지않음:
        return ""
    return 글.strip() if 코드 == 0 else ""


def main():
    ap = argparse.ArgumentParser(description="지금 나가는 예측 하나에서 번호 다섯 개를 거슬러 찾는다")
    ap.add_argument("--포트", default="30696")
    a = ap.parse_args()
    포트 = str(a.포트).strip() or "30696"
    if not 포트.isdigit():
        G.멈춤(f"포트는 숫자입니다. 예: make 계보 포트=30696  (받은 값: {a.포트})")
    주소 = f"http://localhost:{포트}/predict"
    코드, 응답 = 요청(주소)
    if 코드 is None:
        G.멈춤(f"예측 API가 {주소} 에서 답하지 않습니다({응답}).\n  파드가 떠 있는지 봅니다: kubectl get pods -n {G.네임스페이스} -l app={G.API}")
    if 코드 != 200 or not isinstance(응답, dict):
        G.멈춤(f"예측 API가 코드 {코드}로 답했습니다: {응답}\n  요청 한 번으로 다시 봅니다: make 요청 포트={포트}")
    모델, 버전, 파드 = G.모델이름(), 응답.get("모델_버전"), 응답.get("파드", "-")
    print("지금 나가는 예측 하나에서 번호 다섯 개를 거슬러 찾습니다.")
    print(f"  보낸 곳: {주소}   응답 코드: {코드}")
    print(f"  예측: {응답.get('소요시간_분', '-')}분   답한 파드: {파드}")

    실행, 데이터, 학습파일, 승인자, 승인때, 까닭 = "없음", "없음", "", "없음", "", {}
    if not 버전:
        까닭["실행"] = 까닭["데이터"] = 까닭["승인"] = "응답에 모델 버전이 없어 찾지 못했습니다"
    else:
        try:
            v = G.버전정보(모델, 버전)
            if v is None:
                까닭["실행"] = 까닭["데이터"] = 까닭["승인"] = f"모델 레지스트리에 {모델} 버전 {버전}이 없습니다"
            else:
                실행 = (v["실행"] or "없음")[:8]
                r = G.실행정보(v["실행"])
                if r:
                    학습파일 = r["설정"].get("학습파일", "")
                    데이터 = r["설정"].get("학습파일_번호") or v["기록"].get("데이터_번호") or "없음"
                if 데이터 == "없음":
                    까닭["데이터"] = "그 실행의 기록에 학습에 쓴 파일의 번호가 없습니다"
                승인자, 승인때 = v["기록"].get("승인자", "없음"), v["기록"].get("승인_때", "")
                if 승인자 == "없음":
                    까닭["승인"] = "이 모델 버전에는 승인 기록이 없습니다"
        except G.닿지않음:
            까닭["실행"] = 까닭["데이터"] = 까닭["승인"] = "실험 기록 서버가 답하지 않아 찾지 못했습니다(make 시작 스택=공용)"
    이미지 = 이미지찾기(파드)
    태그 = 이미지.rsplit(":", 1)[1] if ":" in 이미지.rsplit("/", 1)[-1] else ("없음" if not 이미지 else 이미지)

    줄들 = [
        [1, "모델 버전", 버전 or "없음", "응답"],
        [2, "실행 번호", 실행, 까닭.get("실행") or f"모델 레지스트리의 {모델} 버전 {버전}"],
        [3, "데이터 번호", 데이터, 까닭.get("데이터") or f"실험 기록의 실행 {실행} (학습에 쓴 파일의 번호)"],
        [4, "이미지 태그", 태그, f"답한 파드의 이미지 {이미지}" if 이미지 else "파드의 이미지를 읽지 못했습니다(kubectl)"],
        [5, "승인 기록", 승인자, 까닭.get("승인") or f"모델 레지스트리의 버전 {버전}, {G.기록파일.name} ({승인때}에 승인)"],
    ]
    print()
    print(G.표(["차례", "번호", "값", "적혀 있던 곳"], 줄들, 오른쪽={0}))
    print()
    if 학습파일:
        print(f"학습에 쓴 파일: {학습파일}")
    print(f"한 줄로: 예측 {응답.get('소요시간_분', '-')}분 / 모델 버전 {버전 or '없음'} / 실행 번호 {실행} / 데이터 번호 {데이터} / 이미지 태그 {태그} / "
          f"승인 {승인자}")
    파일줄 = [줄 for 줄 in G.기록줄들() if 버전 and f"에서 {G.으로(버전)} |" in 줄]
    if 파일줄:
        print(f"승인 기록 파일({G.기록파일.name})에 남은 줄:")
        print(f"  {파일줄[-1]}")

if __name__ == "__main__":
    main()
