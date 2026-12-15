"""조금씩 내보내기: 예측 API의 파드 열 개 가운데 몇 개만 새 모델 버전으로 띄운다. make 조금씩 개수=1 이 부른다.

  python 도구/조금씩.py --개수 1      파드 열 개 가운데 하나만 새 모델 버전, 아홉은 옛 버전
  python 도구/조금씩.py --개수 5      다섯은 새 버전, 다섯은 옛 버전
  python 도구/조금씩.py --개수 10     모두 새 버전으로 바꾼다(파드를 차례로 바꾸고, 따로 띄웠던 파드는 걷는다)
  python 도구/조금씩.py --개수 0      모두 옛 버전으로 둔다(따로 띄웠던 새 버전의 파드를 걷는다)

새 모델 버전은 승인해 내보낸 적이 있는 버전(모델 레지스트리의 별칭 champion)이고, 옛 버전은 지금 Deployment bike-api의 파드가 읽는 버전이다.
그래서 먼저 바로 앞 기록으로 되돌린 뒤에 쓴다: kubectl rollout undo deploy/bike-api -n qa

요청이 나뉘는 방식: Service bike-api는 레이블 app=bike-api가 붙은 준비된 파드 모두에 요청을 고르게 나눠 보낸다.
새 버전의 파드를 같은 레이블로 다른 Deployment(bike-api-new)에 띄우면, 요청이 가는 몫은 파드 수의 비율이 된다(열 개 가운데 하나면 열 번에 한 번쯤).
몇 번째 요청이 어느 파드로 갈지는 정해져 있지 않아서, 서른 번을 보내 세어 보면 횟수가 보낼 때마다 조금씩 다르다.
이 PC의 Ubuntu에서 바로 돈다(표준 라이브러리만)."""
import argparse
import copy
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import 개선_공용 as G  # noqa: E402
from 배포 import 기다릴_초, 모델바꾸기, 안바뀜글  # noqa: E402


def 수맞춤(글, 이름, 최소, 최대, 예):
    try:
        값 = int(str(글).strip())
    except ValueError:
        G.멈춤(f"{이름}는 {최소}부터 {최대}까지의 정수입니다. 예: {예}  (받은 값: {글 or '없음'})")
    if not 최소 <= 값 <= 최대:
        G.멈춤(f"{이름}는 {최소}부터 {최대}까지의 정수입니다. 예: {예}  (받은 값: {글})")
    return 값


def 새설계(설계: dict, 모델: str, 버전: int, 개수: int) -> dict:
    """지금의 Deployment와 같은 파드를 새 모델 버전으로 띄우는 Deployment(bike-api-new). 레이블 app=bike-api가 같아서 Service가 함께 고른다."""
    레이블 = {"app": G.API, "track": "new"}
    파드 = copy.deepcopy(설계["spec"]["template"]["spec"])
    for c in 파드["containers"]:
        c["env"] = [e for e in c.get("env", []) if e.get("name") != "MODEL_URI"] + [{"name": "MODEL_URI", "value": f"models:/{모델}/{버전}"}]
    return {"apiVersion": "apps/v1", "kind": "Deployment",
            "metadata": {"name": G.새API, "namespace": G.네임스페이스, "labels": 레이블,
                         "annotations": {"kubernetes.io/change-cause": f"모델 버전 {버전} (조금씩 내보내기)"}},
            "spec": {"replicas": 개수, "selector": {"matchLabels": 레이블}, "template": {"metadata": {"labels": 레이블}, "spec": 파드}}}


def 맞추기(이름: str, 개수: int):
    코드, 글 = G.쿠베("scale", f"deploy/{이름}", "-n", G.네임스페이스, f"--replicas={개수}", 시간=60)
    if 코드 != 0:
        raise G.닿지않음((글.strip().splitlines() or [""])[-1][:200])
    if not G.차례로기다림(이름, 기다릴_초):
        G.멈춤(안바뀜글(이름), 1)


def 걷기():
    """따로 띄웠던 새 버전의 파드(Deployment bike-api-new)를 걷고, 그 파드가 모두 사라질 때까지 기다린다."""
    G.쿠베("delete", "deploy", G.새API, "-n", G.네임스페이스, "--ignore-not-found", 시간=120)
    G.쿠베("wait", "--for=delete", "pod", "-n", G.네임스페이스, "-l", f"app={G.API},track=new", "--timeout=120s", 시간=150)


def 끝글(전체: int):
    print("지금 요청을 받는 파드")
    print(G.버전별파드표(G.파드들()))
    print("요청이 어느 모델 버전으로 가는지 보려면: make 요청30")


def main():
    ap = argparse.ArgumentParser(description="파드 열 개 가운데 몇 개만 새 모델 버전으로 띄운다")
    ap.add_argument("--개수", default="")
    ap.add_argument("--전체", default="")
    a = ap.parse_args()
    전체 = 수맞춤(a.전체 or "10", "전체", 2, 20, "make 조금씩 개수=1 전체=10")
    if str(a.개수).strip() == "":
        G.멈춤(f"새 모델 버전으로 띄울 파드의 수가 필요합니다. 예: make 조금씩 개수=1   (0부터 {전체}까지)")
    개수 = 수맞춤(a.개수, "개수", 0, 전체, "make 조금씩 개수=1")
    모델 = G.모델이름()
    try:
        설계, 따로 = G.설계읽기(G.API), G.설계읽기(G.새API)
    except G.닿지않음 as e:
        G.멈춤(G.클러스터없음글(str(e)), 2)
    if 설계 is None:
        G.멈춤(G.API없음글())
    try:
        지금 = G.별칭버전(모델, G.지금별칭)
    except G.닿지않음:
        G.멈춤(G.서버없음글(), 2)
    옛 = G.고정버전(G.모델주소(설계))
    if 지금 is None or not 지금["기록"].get("승인자") or 옛 is None:
        G.멈춤("승인해 내보낸 새 모델 버전이 아직 없습니다. 조금씩 내보내기는 승인한 버전으로만 합니다.\n"
              "  주제 23의 차례를 먼저 마칩니다: make 견주기 기준=0.5   make 승인 이름=홍길동   make 배포")
    새 = 지금["버전"]
    try:
        if 옛 == 새:                                  # Deployment bike-api가 이미 새 버전이다
            if 따로 is not None:                       # 모두 바꾼 뒤 걷기 전에 멈춘 적이 있으면 마저 걷는다
                맞추기(G.API, 전체)
                걷기()
            elif 개수 == 전체 and 설계["spec"].get("replicas") != 전체:
                맞추기(G.API, 전체)
            if 개수 == 전체:
                print(f"파드 {전체}개가 모두 모델 버전 {새}입니다.")
                끝글(전체)
                return
            G.멈춤(f"지금 파드가 모두 모델 버전 {새}입니다. 몇 개만 새 버전으로 띄워 보려면 먼저 바로 앞 기록으로 되돌립니다.\n"
                  f"  kubectl rollout undo deploy/{G.API} -n {G.네임스페이스}   그다음 같은 명령을 다시 칩니다")

        G.연결확인()
        if 개수 == 0:
            print(f"파드 {전체}개를 모두 옛 모델 버전 {G.으로(옛)} 둡니다.")
            맞추기(G.API, 전체)
            걷기()
        elif 개수 < 전체:
            print(f"파드 {전체}개 가운데 {개수}개만 모델 버전 {G.으로(새)} 띄웁니다. 나머지 {전체 - 개수}개는 모델 버전 {옛} 그대로입니다.")
            지금새 = (따로 or {}).get("spec", {}).get("replicas", 0)
            def 새쪽():
                print(f"  모델 버전 {새}의 파드를 {개수}개로 맞춥니다(Deployment {G.새API}).")
                코드, 글 = G.쿠베("apply", "-f", "-", 입력=json.dumps(새설계(설계, 모델, 새, 개수), ensure_ascii=False), 시간=60)
                if 코드 != 0:
                    raise G.닿지않음((글.strip().splitlines() or [""])[-1][:200])
                if not G.차례로기다림(G.새API, 기다릴_초):
                    G.멈춤(안바뀜글(G.새API), 1)
            def 옛쪽():
                print(f"  모델 버전 {옛}의 파드를 {전체 - 개수}개로 맞춥니다(Deployment {G.API}).")
                맞추기(G.API, 전체 - 개수)
            # 늘리는 쪽을 먼저 하고 줄이는 쪽을 나중에 한다(요청을 받는 파드가 모자라지 않게)
            for 일 in ((새쪽, 옛쪽) if 개수 >= 지금새 else (옛쪽, 새쪽)):
                일()
        else:
            print(f"파드 {전체}개를 모두 모델 버전 {G.으로(새)} 바꿉니다(새 파드가 준비된 뒤에 옛 파드를 내립니다).")
            print(f"  Deployment {G.API}의 파드를 차례로 모델 버전 {G.으로(새)} 바꿉니다.")
            모델바꾸기(G.API, 설계, 모델, 새, f"모델 버전 {새} (조금씩 내보낸 뒤 모두 바꿈)")
            if not G.차례로기다림(G.API, 기다릴_초):
                G.멈춤(안바뀜글(G.API), 1)
            print(f"  Deployment {G.API}의 파드를 {전체}개로 맞춥니다.")
            맞추기(G.API, 전체)
            if 따로 is not None:
                print(f"  따로 띄웠던 파드(Deployment {G.새API})를 걷습니다.")
                걷기()
        끝글(전체)
    except G.닿지않음 as e:
        G.멈춤(f"끝까지 하지 못했습니다: {e}\n  클러스터가 켜져 있는지 본 뒤 같은 명령을 다시 칩니다: kubectl get nodes", 2)


if __name__ == "__main__":
    main()
