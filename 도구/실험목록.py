"""실험 목록(주제 18): MLflow 'hunjang-훈장님' 실험의 골든게이트 실행을 최근 것부터 표로. make 실험목록 [개수=10]"""
import argparse
import json
import os
import time
import unicodedata

from mlflow import MlflowClient


def 폭(s):
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in str(s))


def 칸(s, n, 오른쪽=False):
    s = str(s)
    while 폭(s) > n:
        s = s[:-1]
    빈 = " " * (n - 폭(s))
    return 빈 + s if 오른쪽 else s + 빈


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--개수", type=int, default=10)
    ap.add_argument("--실험", default="hunjang-훈장님")
    a = ap.parse_args()
    os.environ.setdefault("MLFLOW_TRACKING_URI", "http://localhost:5000")
    os.environ["MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR"] = "false"   # params.json 받을 때 진행 막대가 표를 가리지 않게
    c = MlflowClient()
    exp = c.get_experiment_by_name(a.실험)
    if not exp:
        raise SystemExit(f"멈춤: 실험 '{a.실험}'이 MLflow에 없습니다. make 실험 이름표=… 를 먼저.")
    runs = []   # MLflow 태그 검색은 IN을 받지 않아 두 번 찾아 합친다
    for 종류 in ("골든게이트", "골든게이트(일부)"):
        runs += c.search_runs([exp.experiment_id], f"tags.종류 = '{종류}'", order_by=["attributes.start_time DESC"], max_results=a.개수)
    runs = sorted(runs, key=lambda r: r.info.start_time, reverse=True)[:a.개수]
    머리 = [("실행", 8), ("이름표", 28), ("때", 11), ("프롬프트", 8), ("온도", 5), ("통과율", 6), ("말투", 5), ("p95(ms)", 8), ("불", 6)]
    print("  ".join(칸(h, n) for h, n in 머리))
    for r in runs:
        p, m = r.data.params, r.data.metrics
        try:   # 실행에 남긴 params.json(판 전체)에서 생성 온도
            with open(c.download_artifacts(r.info.run_id, "params.json"), encoding="utf-8") as f:
                온도 = json.load(f)["모델"]["생성"]["temperature"]
        except Exception:  # noqa: BLE001
            온도 = "-"
        때 = time.strftime("%m-%d %H:%M", time.localtime(r.info.start_time / 1000))
        값 = [r.info.run_id[:8], r.info.run_name, 때, p.get("prompt_version", "-"), 온도,
              f"{m.get('자동체크_통과율', 0):.0%}", f"{m.get('말투_평균', 0):.2f}", f"{m.get('턴_지연_p95_ms', 0):.0f}",
              ("초록" if r.data.tags.get("초록불") == "True" else "빨강") + ("(일부)" if r.data.tags.get("종류") == "골든게이트(일부)" else "")]
        print("  ".join(칸(v, n, 오른쪽=i >= 4) for i, (v, (_, n)) in enumerate(zip(값, 머리))))
