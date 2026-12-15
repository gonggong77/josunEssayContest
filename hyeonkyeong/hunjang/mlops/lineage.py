"""계보: 지금 떠 있는 훈장님 서버의 대답 하나가 '누가, 언제, 무엇으로' 만든 판인지 번호로 보인다(수업 킷 도구/계보.py 의 훈장님판).

  python mlops/lineage.py [--주소 http://localhost:8000]
번호 다섯 개: ① 레지스트리 판(이름@별칭=버전) ② 골든게이트 실행 id ③ 골든셋 해시(+어댑터 학습 데이터 해시) ④ 프롬프트·설정 해시 ⑤ 승인 기록
"""
import argparse
import json
import os
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hunjang import config  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--주소", default="http://localhost:8000")
a = ap.parse_args()
v = json.load(urllib.request.urlopen(f"{a.주소}/version", timeout=10))
reg = v.get("registry") or {}
print(f"① 판        {reg.get('name')}@{reg.get('alias')} = 버전 {reg.get('version')}   ({v['hunjang_version']}, 모델 {v['llm_backend']}:{v['model']}, 어댑터 {v.get('adapter')})")
print(f"④ 프롬프트  {v['prompt_version']} (해시 {v['prompt_hash']}), 설정 해시 {v['params_hash']}")
# 컨테이너로 띄운 서버(4090 Compose)면 이미지 태그·코드 커밋이 있다. nohup이면 None
print(f"⑥ 이미지    {v.get('image_tag') or '(없음: 컨테이너가 아님)'}   코드 커밋 {v.get('git_sha') or '-'}"
      + (f"   서비스 덮어쓰기 {v['service_overrides']['file']}" if v.get("service_overrides") else ""))
if not reg.get("version"):
    print("   레지스트리에서 내려받은 판이 아닙니다(params.yaml 그대로 뜬 서버). register.py --내려받기 champion 으로 띄우면 ②③⑤가 나옵니다.")
    sys.exit(0)
try:
    import mlflow
    from mlflow import MlflowClient
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", config.load_params()["추적"]["서버"]))
    c = MlflowClient()
    r = c.get_run(reg["run_id"])
    mv = c.get_model_version(reg["name"], reg["version"])
    print(f"② 실행      {r.info.run_id} ({r.info.run_name}) 통과율 {r.data.metrics.get('자동체크_통과율', 0):.0%}, 말투 {r.data.metrics.get('말투_평균', 0):.2f}")
    print(f"③ 데이터    골든셋 {r.data.params.get('golden')} sha {r.data.params.get('golden_sha')}"
          + (f", 어댑터 학습 데이터 sha {r.data.params.get('train_data_sha')}" if r.data.params.get("train_data_sha") else ""))
    ok = {k[3:]: x for k, x in mv.tags.items() if k.startswith("승인_")}
    print(f"⑤ 승인      {ok or '없음'}")
except Exception as e:  # noqa: BLE001
    print(f"MLflow를 읽지 못했습니다: {type(e).__name__}: {e}")
