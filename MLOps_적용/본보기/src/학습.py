"""학습하고 실험 기록 서버(MLflow)에 기록을 남긴다. make 실험 이 바탕 이미지의 컨테이너에서 부른다(도구/실험.py).

  python src/학습.py                              설정 파일(params.yaml)의 값 그대로 한 번
  python src/학습.py --이름표 깊이3 --최대깊이 3     값 하나를 명령에서 바꿔 한 번(설정 파일은 고치지 않는다)
  python src/학습.py --다시 1                      실험 목록의 차례 1번 실행이 남긴 설정값으로 다시 한 번(실행 번호 앞 여덟 자를 써도 된다: --다시 0123abcd)

실행 하나(run)에 남기는 것: 설정값(모델, 학습률, 최대깊이 …), 학습에 쓴 파일과 그 파일의 번호(md5 앞 여덟 자), 오차(MAE, 분), 모델 파일.
숫자(설정값, 오차)는 실험 기록 서버의 데이터베이스에, 모델 파일은 저장소의 mlflow 버킷에 들어간다."""
import argparse
import hashlib
import logging
import os
import pathlib
import sys
import time
import warnings

import mlflow
import mlflow.sklearn
import yaml
from mlflow.models import infer_signature
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.linear_model import LinearRegression
from sklearn.metrics import mean_absolute_error

sys.path.insert(0, os.path.dirname(__file__))
from 준비 import 준비  # noqa: E402

# MLflow 3.x는 scikit-learn 모델을 skops(안전 형식)로 저장한다. 나무 모델은 아래 형식을 "믿는다"고 알려 줘야 저장되고 열린다.
# 첫 줄은 hgb, 둘째 줄은 rf가 쓴다(둘째 줄이 없으면 모델=rf 가 저장에서 멈춘다. 2026-11-14 Mac에서 확인). 우리가 방금 만든 파일이라 믿어도 된다.
신뢰형식 = ["sklearn.ensemble._hist_gradient_boosting.predictor.TreePredictor",
        "sklearn.tree._tree.Tree"]
모델종류 = ("linear", "hgb", "rf")
덮는값 = ("모델", "학습률", "최대깊이")          # 명령에서 바꿀 수 있는 설정값(설정 파일의 '모델:' 아래 칸. '모델'은 그 가운데 '종류')


def 파일번호(경로: str) -> str:
    """파일 내용의 md5. 넷째 날 DVC가 .dvc 파일에 적는 md5와 같은 값이다. 내용이 한 글자라도 다르면 번호가 달라진다."""
    h = hashlib.md5()
    with open(경로, "rb") as f:
        for 덩이 in iter(lambda: f.read(1 << 20), b""):
            h.update(덩이)
    return h.hexdigest()


def 모델만들기(m: dict):
    if m["종류"] == "linear":
        return LinearRegression()
    if m["종류"] == "rf":
        return RandomForestRegressor(n_estimators=m["나무수"], max_depth=m["최대깊이"], random_state=m["시드"], n_jobs=-1)
    return HistGradientBoostingRegressor(learning_rate=m["학습률"], max_depth=m["최대깊이"], random_state=m["시드"])


def 값덮기(params: dict, 모델=None, 학습률=None, 최대깊이=None) -> list[str]:
    """명령에서 준 값으로 설정 파일의 값을 덮는다(파일은 그대로다). 바뀐 값을 '최대깊이 6 대신 3' 꼴로 돌려준다."""
    m, 바뀜 = params["모델"], []
    for 칸, 새값 in (("종류", 모델), ("학습률", 학습률), ("최대깊이", 최대깊이)):
        if 새값 is not None and 새값 != m[칸]:
            바뀜.append(f"{'모델' if 칸 == '종류' else 칸} {m[칸]} 대신 {새값}")
            m[칸] = 새값
    return 바뀜


def 실행찾기(클라이언트, 실험이름: str, 번호: str):
    """실행 하나를 찾는다. 번호가 1~3자리 숫자면 실험 목록의 차례(기록한 차례대로 1, 2, 3 …), 그 밖에는 실행 번호(전체나 앞 여덟 자)."""
    실험 = 클라이언트.get_experiment_by_name(실험이름)
    목록 = 클라이언트.search_runs([실험.experiment_id], order_by=["attributes.start_time ASC"], max_results=1000) if 실험 else []
    if 번호.isdigit() and len(번호) <= 3:
        if not 1 <= int(번호) <= len(목록):
            raise SystemExit(f"차례 {번호}번 실행이 없습니다. 실행은 {len(목록)}개입니다(make 실험목록 의 '차례' 칸).")
        return 목록[int(번호) - 1]
    후보 = [r for r in 목록 if r.info.run_id.startswith(번호)]
    if len(후보) != 1:
        raise SystemExit(f"실행 번호가 {번호} 인 실행을 하나로 정하지 못했습니다(찾은 수 {len(후보)}개). make 실험목록 의 '차례'나 '실행 번호' 칸을 그대로 옮겨 적습니다.")
    return 후보[0]


def 학습(params: dict, 이름표: str | None = None, 조용히=False, 바뀜: list[str] | None = None) -> str:
    서버 = os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"])
    mlflow.set_tracking_uri(서버)
    for 칸 in ("학습", "검증"):
        if not pathlib.Path(params["데이터"][칸]).exists():
            raise SystemExit(f"{칸} 파일이 없습니다: {params['데이터'][칸]}  (실습 킷 폴더에서 make 검사 로 데이터 칸을 봅니다)")
    실험 = mlflow.set_experiment(params["추적"]["실험이름"])
    번호 = 파일번호(params["데이터"]["학습"])
    X학, y학 = 준비(params["데이터"]["학습"], params)
    X검, y검 = 준비(params["데이터"]["검증"], params, 규칙적용여부=False)
    with mlflow.start_run(run_name=이름표) as run:
        # 1) 설정값과, 학습에 쓴 파일(이름과 번호)을 적는다
        mlflow.log_params({"모델": params["모델"]["종류"], **{k: v for k, v in params["모델"].items() if k != "종류"},
                           "규칙_최대_분": params["규칙"]["소요시간_최대_분"], "학습파일": params["데이터"]["학습"], "학습파일_번호": 번호[:8]})
        mlflow.set_tags({"학습파일_md5": 번호, "바꾼값": ", ".join(바뀜) if 바뀜 else "없음"})
        if 이름표:
            mlflow.set_tag("이름표", 이름표)
        # 2) 학습 파일(1월)로 모델을 만든다
        t = time.time()
        모델 = 모델만들기(params["모델"]).fit(X학, y학)
        학습초 = time.time() - t
        # 3) 검증 파일(2월)로 오차를 잰다
        예측 = 모델.predict(X검)
        mae = mean_absolute_error(y검, 예측)
        mlflow.log_metrics({"MAE_분": round(mae, 3), "학습_초": round(학습초, 2), "학습행수": len(X학)})
        # 4) 모델 파일을 저장소에 올린다
        mlflow.sklearn.log_model(모델, name="model", signature=infer_signature(X학, 예측[:5]), input_example=X학.head(3),
                                 skops_trusted_types=신뢰형식)
        실행번호 = run.info.run_id
    if not 조용히:
        m = params["모델"]
        print(f"학습에 쓴 파일: {params['데이터']['학습']}  (파일 번호 {번호[:8]}, {len(X학):,}행)")
        print(f"설정값: 모델 {m['종류']}, 학습률 {m['학습률']}, 최대깊이 {m['최대깊이']}   "
              + (f"(명령에서 바꾼 값: {', '.join(바뀜)})" if 바뀜 else "(설정 파일 params.yaml의 값 그대로)"))
        print(f"오차(MAE): {mae:.3f}분   (검증 파일 {len(X검):,}행으로 잼)")
        print(f"모델을 만드는 데 {학습초:.1f}초 걸렸습니다.")
        print(f"실행 번호(run id): {실행번호}")
        print(f"  앞 여덟 자: {실행번호[:8]}")
        print(f"기록한 곳: 실험 '{params['추적']['실험이름']}'   화면: {서버}/#/experiments/{실험.experiment_id}/runs/{실행번호}")
    return 실행번호


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="설정 파일대로 학습하고 실험 기록 서버(MLflow)에 기록한다")
    ap.add_argument("--이름표", "--별명", dest="이름표", default=None, help="실행에 붙일 이름(기록 화면의 Run Name)")
    ap.add_argument("--모델", default=None, help="linear, hgb, rf 가운데 하나")
    ap.add_argument("--학습률", type=float, default=None)
    ap.add_argument("--최대깊이", type=int, default=None)
    ap.add_argument("--다시", default=None, metavar="실행", help="그 실행이 남긴 설정값으로 다시 한 번(실험 목록의 차례나 실행 번호 앞 여덟 자)")
    ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    warnings.filterwarnings("ignore")                            # 화면에는 아래의 한국어 줄만 남긴다(라이브러리의 영어 안내는 숨긴다)
    logging.getLogger("mlflow").setLevel(logging.ERROR)
    os.environ.setdefault("MLFLOW_SUPPRESS_PRINTING_URL_TO_STDOUT", "true")
    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    if a.모델 is not None:
        a.모델 = a.모델.strip().lower()
        if a.모델 not in 모델종류:
            raise SystemExit(f"모델은 {', '.join(모델종류)} 가운데 하나입니다(받은 값: {a.모델})")
    if a.학습률 is not None and not 0 < a.학습률 <= 1:
        raise SystemExit(f"학습률은 0보다 크고 1 이하인 수입니다(받은 값: {a.학습률})")
    if a.최대깊이 is not None and not 1 <= a.최대깊이 <= 30:
        raise SystemExit(f"최대깊이는 1부터 30까지의 정수입니다(받은 값: {a.최대깊이})")
    if a.다시:
        mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
        옛 = 실행찾기(mlflow.MlflowClient(), params["추적"]["실험이름"], a.다시.strip())
        p = 옛.data.params
        print(f"실행 {옛.info.run_id[:8]}의 기록에서 읽은 설정값: 모델 {p.get('모델')}, 학습률 {p.get('학습률')}, 최대깊이 {p.get('최대깊이')}")
        if p.get("학습파일") and p["학습파일"] != params["데이터"]["학습"]:
            params["데이터"]["학습"] = p["학습파일"]
        if p.get("학습파일_번호") and pathlib.Path(params["데이터"]["학습"]).exists():
            지금 = 파일번호(params["데이터"]["학습"])[:8]
            print(f"학습 파일의 번호: 그때 {p['학습파일_번호']}, 지금 {지금}  " + ("(같은 파일입니다)" if 지금 == p["학습파일_번호"] else "(파일이 달라졌습니다. 같은 결과가 나오지 않을 수 있습니다)"))
        a.모델 = a.모델 or p.get("모델")
        a.학습률 = a.학습률 if a.학습률 is not None else (float(p["학습률"]) if p.get("학습률") else None)
        a.최대깊이 = a.최대깊이 if a.최대깊이 is not None else (int(p["최대깊이"]) if p.get("최대깊이") else None)
        if p.get("시드"):
            params["모델"]["시드"] = int(p["시드"])
    바뀜 = 값덮기(params, a.모델, a.학습률, a.최대깊이)
    학습(params, a.이름표, 바뀜=바뀜)
