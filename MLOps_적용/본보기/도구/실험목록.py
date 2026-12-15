"""실험 기록 서버(MLflow)에 쌓인 실행을 표로 본다. make 실험목록 이 바탕 이미지의 컨테이너에서 부른다(도구/실험.py).

  python 도구/실험목록.py                 기록한 차례대로 실행 번호, 이름표, 설정값, 학습 파일의 번호, 오차를 한 줄씩
  python 도구/실험목록.py --번호만         실행 번호의 앞 여덟 자만 한 줄에 하나씩(기록한 차례대로)

실행 번호 칸은 앞 여덟 자다. make 등록 실행=… 과 make 실험 다시=… 에 이 여덟 자를 그대로 쓴다."""
import argparse
import datetime
import logging
import os
import unicodedata
import warnings

한국시각 = datetime.timezone(datetime.timedelta(hours=9))


def 폭(글: str) -> int:
    """터미널에서 차지하는 칸 수(한글은 두 칸)."""
    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in 글)


def 칸(글, 너비: int, 오른쪽=False) -> str:
    글 = str(글)
    빈 = " " * max(너비 - 폭(글), 0)
    return 빈 + 글 if 오른쪽 else 글 + 빈


def 표(머리: list, 줄들: list, 오른쪽: set = frozenset()) -> str:
    너비 = [max(폭(str(x)) for x in 열) for 열 in zip(머리, *줄들)]
    return "\n".join("  ".join(칸(x, w, i in 오른쪽) for i, (x, w) in enumerate(zip(줄, 너비))).rstrip() for 줄 in [머리, *줄들])


def 로(값) -> str:
    """숫자 뒤에 '로'나 '으로'를 붙인다(1로, 2로, 3으로, 10으로). 끝자리의 읽는 소리에 받침이 있는지로 고른다."""
    return f"{값}{'으로' if str(값).strip()[-1:] in '036' else '로'}"


def 때(ms) -> str:
    return datetime.datetime.fromtimestamp(ms / 1000, tz=한국시각).strftime("%m-%d %H:%M") if ms else "-"


def 실행들(클라이언트, 실험이름: str):
    """기록한 차례대로(먼저 돌린 것이 위)."""
    실험 = 클라이언트.get_experiment_by_name(실험이름)
    if 실험 is None:
        return None, []
    return 실험, 클라이언트.search_runs([실험.experiment_id], order_by=["attributes.start_time ASC"], max_results=1000)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="실험 기록 서버에 쌓인 실행을 표로 본다")
    ap.add_argument("--번호만", action="store_true")
    ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    warnings.filterwarnings("ignore")
    import mlflow
    import yaml
    logging.getLogger("mlflow").setLevel(logging.ERROR)      # mlflow를 읽은 뒤에 낮춘다(읽을 때 제 수준으로 되돌린다)

    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    이름 = params["추적"]["실험이름"]
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
    실험, 목록 = 실행들(mlflow.MlflowClient(), 이름)
    if a.번호만:
        print("\n".join(r.info.run_id[:8] for r in 목록))
        raise SystemExit
    if not 목록:
        print(f"실험 '{이름}'에 아직 실행이 없습니다. make 실험 을 한 번 돌리면 한 줄이 생깁니다.")
        raise SystemExit
    줄들 = []
    for i, r in enumerate(목록, 1):
        p, m = r.data.params, r.data.metrics
        if r.info.status == "FAILED":             # 도중에 멈춘 실행(모델 파일이 올라가지 않았을 수 있다). 올릴 수 없다
            오차 = "멈춤"
        else:
            오차 = f"{m['MAE_분']:.3f}분" if "MAE_분" in m else ("도는 중" if r.info.status == "RUNNING" else "없음")
        줄들.append([i, r.info.run_id[:8], r.info.run_name or "-", p.get("모델", "-"), p.get("학습률", "-"), p.get("최대깊이", "-"),
                    p.get("학습파일_번호", "-"), 오차, 때(r.info.start_time)])
    print(f"실험 '{이름}'의 실행 {len(목록)}개 (기록한 차례대로)")
    print(표(["차례", "실행 번호", "이름표", "모델", "학습률", "최대깊이", "학습 파일의 번호", "오차(MAE)", "기록한 때"], 줄들, 오른쪽={0, 7}))
    print("실행 번호는 앞 여덟 자입니다. 전체 번호와 모델 파일은 기록 화면에 있습니다: "
          f"{mlflow.get_tracking_uri()}/#/experiments/{실험.experiment_id}/runs")      # /runs 를 붙여야 실행 목록(Training runs)이 바로 열린다(MLflow 3.17)
