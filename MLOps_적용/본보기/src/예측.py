"""모델을 불러와 예측한다. 예측 API(api/app.py)와 make 예측 이 쓴다.

어느 모델을 읽을지는 주소로 정한다(환경 변수 MODEL_URI. 없으면 models:/bike-duration@champion).
  models:/bike-duration@champion    레지스트리의 별칭. 읽는 순간 그 별칭이 가리키는 버전을 가져온다
  models:/bike-duration/2           레지스트리의 버전 번호
  runs:/<실행 번호>/model            실행 하나의 모델(환경 변수 RUN_ID로도 줄 수 있다)
모델은 처음 한 번만 읽어 메모리에 둔다. 별칭이 다른 버전으로 옮겨 가도, 이미 떠 있는 프로그램은 다시 시작해야 새 버전을 읽는다."""
import os
import re

import mlflow
import pandas as pd

_모델 = None
_정보 = {"버전": None, "실행": None}       # 읽은 모델의 레지스트리 버전과 그 모델을 만든 실행 번호(앞 여덟 자)

예시 = {"주행거리_m": 2300, "직선거리_km": 1.3, "시": 8, "요일": 0, "기온_C": -2.0, "강수_mm": 0.0, "풍속_ms": 1.5, "습도_pct": 40}


def 모델주소() -> str:
    if os.environ.get("RUN_ID"):
        return f"runs:/{os.environ['RUN_ID']}/model"
    return os.environ.get("MODEL_URI", "models:/bike-duration@champion")


def 모델정보() -> dict:
    """불러오기()가 읽은 모델의 버전과 실행 번호. 레지스트리를 거치지 않은 주소(runs:/…)면 버전이 None이다."""
    return dict(_정보)


def _풀기(주소: str):
    """주소가 레지스트리의 별칭이나 버전이면 (모델 이름, 버전 번호, 실행 번호)를 돌려준다. 아니면 None."""
    from mlflow import MlflowClient
    m = re.fullmatch(r"models:/([^/@]+)@([^/@]+)", 주소)
    if m:
        v = MlflowClient().get_model_version_by_alias(m.group(1), m.group(2))
        return m.group(1), str(v.version), v.run_id
    m = re.fullmatch(r"models:/([^/@]+)/(\d+)", 주소)
    if m:
        v = MlflowClient().get_model_version(m.group(1), m.group(2))
        return m.group(1), str(v.version), v.run_id
    return None


def 불러오기():
    global _모델
    if _모델 is None:
        mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000"))
        주소 = 모델주소()
        푼 = _풀기(주소)
        if 푼:                                       # 별칭을 버전 번호로 바꿔 그 버전을 읽는다(읽은 버전과 적어 둔 버전이 어긋나지 않게)
            이름, 버전, 실행 = 푼
            _모델 = mlflow.sklearn.load_model(f"models:/{이름}/{버전}")
            _정보.update(버전=버전, 실행=(실행 or "")[:8] or None)
        else:
            _모델 = mlflow.sklearn.load_model(주소)
            m = re.fullmatch(r"runs:/([0-9a-f]+)/.*", 주소)
            _정보.update(버전=None, 실행=m.group(1)[:8] if m else None)
    return _모델


def 예측(입력: dict) -> float:
    모델 = 불러오기()
    X = pd.DataFrame([입력])
    return float(모델.predict(X)[0])


if __name__ == "__main__":
    import logging
    import warnings
    warnings.filterwarnings("ignore")
    logging.getLogger("mlflow").setLevel(logging.ERROR)
    try:
        분 = 예측(예시)
    except Exception as e:  # noqa: BLE001
        raise SystemExit(f"모델을 읽지 못했습니다({모델주소()}): {str(e).splitlines()[0][:200]}\n"
                         "별칭이 붙은 버전이 있는지 make 모델목록 으로 봅니다.")
    정보 = 모델정보()
    print(f"읽은 모델: {모델주소()}" + (f"  (버전 {정보['버전']}, 실행 {정보['실행']})" if 정보["버전"] else (f"  (실행 {정보['실행']})" if 정보["실행"] else "")))
    print("보낸 값: " + ", ".join(f"{k} {v}" for k, v in 예시.items()))
    print(f"예측: {분:.1f}분")
