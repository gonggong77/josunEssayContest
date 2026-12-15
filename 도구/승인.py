"""승인(주제 23): 사람이 이름을 남겨 '이 판을 champion으로 내보내도 된다'고 기록한다.  make 승인 이름=현경 버전=4

  1. 레지스트리 hunjang의 그 버전과 그 버전을 만든 실행을 읽는다.
  2. 실행에 견주기 판정(make 견주기)이 '통과'로 남아 있는지 본다. 없거나 미달이면 멈춘다.
  3. 승인기록.md에 한 줄을 쓰고, register.py로 그 버전에 champion 별칭과 승인자를 붙인다.
서비스는 바뀌지 않는다(바꾸는 일은 make 빌드 → make 그림자 → make 배포).
"""
import argparse
import os
import subprocess
import sys
import time
from pathlib import Path

from mlflow import MlflowClient

ROOT = Path(__file__).resolve().parent.parent
기록 = ROOT / "승인기록.md"
머리 = "# 승인 기록 (사람이 이름을 남기는 자리)\n\n| 승인한 때 | 승인자 | 모델 | 바꾸는 버전 | 후보 실행 | 견주기 | 골든셋 | 통과율 | 판정 |\n|---|---|---|---|---|---|---|---|---|\n"


def 멈춤(말):
    print(f"멈춤: {말}")
    sys.exit(2)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--이름", required=True)
    ap.add_argument("--버전", required=True)
    a = ap.parse_args()
    os.environ.setdefault("MLFLOW_TRACKING_URI", "http://localhost:5000")
    c = MlflowClient()
    try:
        mv = c.get_model_version("hunjang", a.버전)
    except Exception:  # noqa: BLE001
        멈춤(f"레지스트리 hunjang에 버전 {a.버전}이 없습니다. make 모델목록 으로 보세요.")
    지금 = c.get_model_version_by_alias("hunjang", "champion")
    if 지금.version == mv.version:
        멈춤(f"버전 {a.버전}은 이미 champion입니다.")
    run = c.get_run(mv.run_id)
    판정 = run.data.tags.get("견주기_판정")
    if 판정 != "통과":
        멈춤(f"버전 {a.버전}의 실행 {mv.run_id[:8]}에 견주기 통과 판정이 없습니다({판정 or '견주기 안 함'}). make 견주기 후보={mv.run_id[:8]} 를 먼저.")
    줄 = (f"| {time.strftime('%Y-%m-%d %H:%M')} | {a.이름} | hunjang | {지금.version}에서 {mv.version}으로 | {mv.run_id[:8]} "
         f"| {run.data.tags.get('견주기_상대', '-')}, 기준 {run.data.tags.get('견주기_기준', '-')} | {run.data.params.get('golden')} "
         f"| {run.data.metrics.get('자동체크_통과율', 0):.0%} | {판정} |\n")
    print(f"바뀌는 것: 레지스트리 hunjang@champion  버전 {지금.version} → {mv.version}  (실행 {mv.run_id[:8]}, {run.info.run_name})")
    r = subprocess.run([sys.executable, "mlops/register.py", "--별칭", "champion", "--버전", mv.version, "--승인", a.이름],
                       cwd=ROOT / "hyeonkyeong" / "hunjang")
    if r.returncode:
        멈춤("register.py가 별칭을 붙이지 못했습니다(위 출력).")
    if not 기록.exists():
        기록.write_text(머리, encoding="utf-8")
    with open(기록, "a", encoding="utf-8") as f:
        f.write(줄)
    print(f"승인기록.md에 남겼습니다. 서비스는 아직 그대로입니다 → make 판받기 → make 빌드 → make 그림자 → make 배포")
