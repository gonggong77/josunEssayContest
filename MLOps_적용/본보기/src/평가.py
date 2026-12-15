"""배치 채점: 한 달치 파일 전체를 예측해 오차표를 만든다. make 채점 달=2018-07
Day 7 7-0(배치 스코어링)과 Day 8 승격 판단의 근거."""
import argparse, os, sys
import yaml
from sklearn.metrics import mean_absolute_error
sys.path.insert(0, os.path.dirname(__file__))
from 준비 import 준비            # noqa: E402
from 예측 import 불러오기, 모델주소  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser(); ap.add_argument("--달", default="2018-02"); ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    경로 = f"data/시연/따릉이_소요시간_{a.달}.parquet"
    X, y = 준비(경로, params, 규칙적용여부=False)
    모델 = 불러오기()
    예측값 = 모델.predict(X)
    표 = X.copy(); 표["실제_분"] = y.values; 표["예측_분"] = 예측값.round(1); 표["오차_분"] = (표["예측_분"] - 표["실제_분"]).round(1)
    os.makedirs("data/채점", exist_ok=True)
    out = f"data/채점/{a.달}_오차표.parquet"; 표.to_parquet(out, index=False)
    mae = mean_absolute_error(y, 예측값)
    print(f"{a.달}: {len(표):,}건 채점, MAE {mae:.2f}분  (모델 {모델주소()}) → {out}")
    print("시간대별 MAE(분):"); print(표.groupby("시")["오차_분"].apply(lambda e: e.abs().mean()).round(1).to_string())
