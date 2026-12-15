"""재생(주제 22): 4090에 쌓인 앱 답안을 하루씩 보며, 평가 모델이 배운 545 학습 글과 얼마나 달라졌는지 날마다 점수를 매긴다.
수업 킷 감시/재생.py를 우리 앱에 맞춤(거리 계산·판정·감시 DB 표는 그대로).

  make 재생                         모든 날
  make 재생 현재=2026-12            그 달만
  make 재생 기준=1.0                경고 기준을 이번 한 번만 바꿔서
  make 재생 날짜=2026-12-14         그날 하루를 열마다

- 답안은 4090 훈장님 컨테이너 안에서 읽고, 숫자(글자수·문단수·문장수·논제글자수·평균점수)와 날짜만 가져온다. 글·학생 ID는 가져오지 않는다.
- 시험용 학생(stu_test_·stu_smoke_·stu_load_·stu_req_)과 평가를 앱이 넣은 제출(evaluator=given)은 뺀다. --시험포함 으로 넣을 수 있다.
- 기준은 감시/기준_545.json(감시/기준만들기.py). 날마다 한 줄을 노트북 감시 DB(표 metrics, dataset='조선논술')에 남긴다.
"""
import argparse
import datetime
import json
import os
import subprocess
import sys
import unicodedata
from pathlib import Path

import numpy as np
import yaml

여기 = Path(__file__).resolve().parent
sys.path.insert(0, str(여기))
from 특징 import 특징열  # noqa: E402

표만들기 = ("CREATE TABLE IF NOT EXISTS metrics (id serial PRIMARY KEY, day timestamp NOT NULL, kind text NOT NULL, dataset text NOT NULL, "
         "drift_score double precision, drifted_columns int, share_missing double precision, mae double precision, "
         "n_rows int, model text, note text, inserted_at timestamp DEFAULT now())")
시험학생 = ("stu_test_", "stu_smoke_", "stu_load_", "stu_req_")

# 컨테이너 안에서 도는 코드(특징.py + 이 조각). 출력은 숫자와 날짜뿐이다.
꺼내기 = """
import json, sqlite3, sys
시험포함 = sys.argv[1] == "1"
시험학생 = %r
db = sqlite3.connect("file:/app/hyeonkyeong/hunjang/data/hunjang.sqlite3?mode=ro", uri=True)
줄 = []
for sid, src, inp, parent, topic, text, ev, evaluator, at in db.execute(
        "SELECT student_id, source, input_method, parent_id, topic_text, text, eval_json, evaluator, created_at FROM submissions"):
    if not 시험포함 and (sid.startswith(시험학생) or evaluator == "given"):
        continue
    f = 글특징(text, topic)
    try:
        점수 = [x["score"] for x in json.loads(ev).get("항목", []) if x.get("measured", True) and isinstance(x.get("score"), (int, float))]
    except Exception:
        점수 = []
    f["평균점수"] = sum(점수) / len(점수) if 점수 else None
    f.update(날=at[:10], 출처=src, 입력=inp, 고친글=parent is not None, 평가기=evaluator)
    줄.append(f)
print(json.dumps(줄, ensure_ascii=False))
"""


def 멈춤(글):
    print(f"멈춤: {글}")
    sys.exit(2)


def 폭(글):
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in str(글))


def 칸(글, 너비, 왼쪽=False):
    빈 = " " * max(너비 - 폭(글), 0)
    return f"{글}{빈}" if 왼쪽 else f"{빈}{글}"


def 거리(u, v):
    """1차원 Wasserstein 거리(수업 킷과 같은 식)."""
    u = np.sort(np.asarray(u, dtype=float))
    v = np.sort(np.asarray(v, dtype=float))
    u, v = u[~np.isnan(u)], v[~np.isnan(v)]
    if not len(u) or not len(v):
        return float("nan")
    모두 = np.sort(np.concatenate([u, v]), kind="mergesort")
    사이 = np.diff(모두)
    return float(np.sum(np.abs(np.searchsorted(u, 모두[:-1], "right") / len(u) - np.searchsorted(v, 모두[:-1], "right") / len(v)) * 사이))


def 달라진정도(참조, 하루):
    return 거리(참조, 하루) / max(float(np.nanstd(np.asarray(참조, dtype=float))), 0.001)


def 답안읽기(시험포함):
    코드 = (여기 / "특징.py").read_text(encoding="utf-8") + 꺼내기 % (시험학생,)
    r = subprocess.run(["ssh", "ws6", f"docker exec -i josun-hunjang-1 python - {int(시험포함)}"], input=코드,
                       capture_output=True, text=True, timeout=120)
    if r.returncode:
        멈춤(f"4090 훈장님 컨테이너에서 답안을 읽지 못했습니다. make 서버상태 로 josun-hunjang-1이 떠 있는지 보세요.\n{r.stderr[-500:]}")
    return json.loads(r.stdout)


def 감시DB():
    try:
        import psycopg2
        conn = psycopg2.connect(os.environ.get("MONITOR_DB", "postgresql://monitor:monitor@localhost:5433/monitor"), connect_timeout=3)
        conn.autocommit = True
        with conn.cursor() as cur:
            cur.execute(표만들기)
        return conn
    except Exception:  # noqa: BLE001
        return None


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--현재", default="", help="2026-12 처럼 그 달만")
    ap.add_argument("--날짜", default="", help="그날 하루를 열마다")
    ap.add_argument("--기준", type=float, default=None, help="경고 기준(이번 한 번만)")
    ap.add_argument("--시험포함", action="store_true")
    a = ap.parse_args()
    설정 = yaml.safe_load((여기 / "임계값.yaml").read_text(encoding="utf-8"))["조선논술"]
    주의, 경고 = 설정["드리프트점수_주의"], a.기준 if a.기준 is not None else 설정["드리프트점수_경고"]
    기준파일 = 여기 / "기준_545.json"
    if not 기준파일.exists():
        멈춤("기준이 없습니다. python 감시/기준만들기.py 를 먼저 치세요.")
    기준 = json.loads(기준파일.read_text(encoding="utf-8"))
    참조 = 기준["값"]
    답안 = [x for x in 답안읽기(a.시험포함) if x["날"].startswith(a.현재)]
    if not 답안:
        멈춤("고른 기간에 답안이 없습니다(시험용 학생은 뺐습니다. 넣으려면 시험포함=1).")
    날들 = sorted({x["날"] for x in 답안})

    if a.날짜:
        하루 = [x for x in 답안 if x["날"] == a.날짜]
        if not 하루:
            멈춤(f"{a.날짜}에 답안이 없습니다. 있는 날: {', '.join(날들)}")
        print(f"{a.날짜} 답안 {len(하루)}편을 열마다 견줍니다(기준: 545 학습 글 {기준['글수']:,}편).\n")
        print(f"{칸('열', 10, True)}  {칸('그날 가운데값', 13)}  {칸('기준 가운데값', 13)}  {칸('달라진 정도', 11)}")
        for k in 특징열:
            v = [x[k] for x in 하루 if x[k] is not None]
            if v:
                print(f"{칸(k, 10, True)}  {np.median(v):>13.2f}  {np.median(참조[k]):>13.2f}  {달라진정도(참조[k], v):>11.2f}"
                      + ("   (학습 글의 꼴 때문에 늘 다름)" if k in 설정["달라진열_빼기"] else ""))
        sys.exit(0)

    print(f"재생: 앱 답안 {len(답안):,}편을 하루씩 봅니다({날들[0]} ~ {날들[-1]}, 시험용 {'포함' if a.시험포함 else '뺌'}).")
    print(f"견주는 것: 평가 모델이 배운 545 학습 글 {기준['글수']:,}편(데이터 sha {기준['sha256_12']})")
    print(f"경보 기준: 드리프트 점수 {경고:g} 이상이면 경고, {주의:g} 이상이면 주의 (감시/임계값.yaml)")
    print("드리프트 점수 = 그날 평가 모델이 낸 평균 점수 분포가 학습 글 교사 점수 분포와 얼마나 다른지(0이면 같음).")
    print("주의: 학습 글은 교사 7항목 평균, 앱은 모델 11항목 평균이라 잣대가 완전히 같지는 않습니다.\n")
    conn = 감시DB()
    if conn:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM metrics WHERE kind='예측' AND dataset='조선논술'")
    열들 = [k for k in 특징열 if k not in 설정["달라진열_빼기"]]
    print(f"{칸('날짜', 10, True)}  {칸('답안', 4)}  {칸('글자수', 6)}  {칸('평균점수', 8)}  {칸('드리프트 점수', 13)}  {칸('달라진 열', 9)}  판정")
    집계, 울린날 = {"정상": 0, "주의": 0, "경고": 0, "적음": 0}, []
    for 날 in 날들:
        하루 = [x for x in 답안 if x["날"] == 날]
        점수들 = [x["평균점수"] for x in 하루 if x["평균점수"] is not None]
        점수 = 달라진정도(참조["평균점수"], 점수들) if 점수들 else float("nan")
        달라진 = sum(달라진정도(참조[k], [x[k] for x in 하루]) >= 설정["달라진열_기준"] for k in 열들)
        if len(하루) < 설정["최소_답안수"]:
            결과 = "적음"
        else:
            결과 = "경고" if 점수 >= 경고 else ("주의" if 점수 >= 주의 else "정상")
        집계[결과] += 1
        if 결과 == "경고":
            울린날.append(날)
        평균 = f"{np.mean(점수들):.2f}" if 점수들 else "-"
        print(f"{날}  {len(하루):>4}  {np.median([x['글자수'] for x in 하루]):>6.0f}  {평균:>8}  {점수:>13.3f}  {달라진:>6}/{len(열들)}  {결과}")
        if conn:
            with conn.cursor() as cur:
                cur.execute("INSERT INTO metrics (day, kind, dataset, drift_score, drifted_columns, share_missing, mae, n_rows, model, note) "
                            "VALUES (%s,'예측','조선논술',%s,%s,%s,NULL,%s,%s,%s)",
                            (datetime.datetime.fromisoformat(날), None if np.isnan(점수) else 점수, int(달라진),
                             1 - len(점수들) / len(하루), len(하루), "josun-eval@champion", 결과))
    print(f"\n재생 끝: {len(날들)}일 가운데 정상 {집계['정상']}일, 주의 {집계['주의']}일, 경고 {집계['경고']}일, 답안이 적어 판정 안 함 {집계['적음']}일")
    print(f"경보가 울린 날(드리프트 점수 {경고:g} 이상): {len(울린날)}일" + (f"   {', '.join(울린날)}" if 울린날 else ""))
    if 울린날:
        print("다음 걸음은 사람이 정합니다.")
        print(f"  그날 무엇이 달랐는지: make 재생 날짜={울린날[0]}")
        print("  평가 판을 바꿔 견주기: make 재학습 → make 견주기 (걸음 10)")
    if not conn:
        print("(감시 데이터베이스에 닿지 않아 대시보드에는 그려지지 않았습니다. make -C ~/mlops 시작 스택=감시)")
