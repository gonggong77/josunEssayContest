"""모델 레지스트리(MLflow): 실행 하나의 모델을 올리고, 별칭을 붙이거나 옮기고, 목록을 본다.
make 등록, make 별칭, make 모델목록 이 바탕 이미지의 컨테이너에서 부른다(도구/실험.py).

  python 도구/등록.py --올리기                     아직 올리지 않은 실행 가운데 오차가 가장 작은 것의 모델을 올린다. 새 버전 번호가 붙는다(1, 2, 3 …)
  python 도구/등록.py --올리기 --실행 2             실험 목록의 차례 2번 실행을 올린다(실행 번호 앞 여덟 자를 써도 된다: --실행 0123abcd)
  python 도구/등록.py --별칭 champion              올린 버전 가운데 오차가 가장 작은 버전에 별칭 champion을 붙인다(다른 버전에 있었으면 옮긴다)
  python 도구/등록.py --별칭 champion --버전 2      별칭 champion이 버전 2를 가리키게 한다
  python 도구/등록.py --목록                        버전마다 별칭, 실행 번호, 이름표, 오차를 표로 본다

올리기와 별칭 붙이기는 서로 다른 일이다. 올리기만 하면 별칭은 가리키던 버전을 그대로 가리킨다.
모델을 읽는 쪽(src/예측.py, 예측 API)은 버전 번호가 아니라 별칭으로 읽는다: models:/bike-duration@champion"""
import argparse
import contextlib
import io
import logging
import os
import sys
import warnings

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from 실험목록 import 때, 로, 실행들, 표  # noqa: E402


def 오차(r):
    """끝까지 돈 실행의 오차(MAE, 분). 도중에 멈춘 실행이나 오차가 없는 실행은 None."""
    return r.data.metrics.get("MAE_분") if r.info.status == "FINISHED" else None


def 실행찾기(클라이언트, 실험이름: str, 번호: str | None, 이름: str):
    """올릴 실행 하나를 정한다. (실행, 고른 까닭)
    번호가 없으면: 아직 올리지 않은 실행 가운데 오차가 가장 작은 것(같으면 먼저 기록한 것).
    번호가 1~3자리 숫자면: 실험 목록의 차례(기록한 차례대로 1, 2, 3 …).  그 밖에는: 실행 번호(전체나 앞 여덟 자)."""
    실험 = 클라이언트.get_experiment_by_name(실험이름)
    목록 = 실행들(클라이언트, 실험이름)[1] if 실험 else []
    if not 목록:
        raise SystemExit(f"실험 '{실험이름}'에 실행이 없습니다. make 실험 을 먼저 돌립니다.")
    if not 번호:
        try:
            올린것 = {v.run_id for v in 클라이언트.search_model_versions(f"name='{이름}'")}
        except Exception:  # noqa: BLE001
            올린것 = set()
        후보 = [r for r in 목록 if 오차(r) is not None and r.info.run_id not in 올린것]
        if not 후보:
            raise SystemExit("아직 올리지 않은 실행이 없습니다. 올린 실행을 한 번 더 올리려면 차례를 줍니다. 예: make 등록 실행=1")
        r = min(후보, key=lambda r: (오차(r), r.info.start_time))
        return r, f"아직 올리지 않은 실행 {len(후보)}개 가운데 오차가 가장 작은 실행을 골랐습니다(차례 {목록.index(r) + 1}, 오차 {오차(r):.3f}분)."
    if 번호.isdigit() and len(번호) <= 3:
        if not 1 <= int(번호) <= len(목록):
            raise SystemExit(f"차례 {번호}번 실행이 없습니다. 실행은 {len(목록)}개입니다(make 실험목록 의 '차례' 칸).")
        return 목록[int(번호) - 1], ""
    후보 = [r for r in 목록 if r.info.run_id.startswith(번호)]
    if len(후보) != 1:
        raise SystemExit(f"실행 번호가 {번호} 인 실행을 하나로 정하지 못했습니다(찾은 수 {len(후보)}개). make 실험목록 의 '차례'나 '실행 번호' 칸을 그대로 옮겨 적습니다.")
    return 후보[0], ""


def 가장나은버전(클라이언트, 이름: str):
    """올린 버전 가운데 그 실행의 오차가 가장 작은 버전(같으면 번호가 작은 것). 없으면 None."""
    from mlflow.exceptions import MlflowException
    후보 = []
    for v in 클라이언트.search_model_versions(f"name='{이름}'"):
        try:
            e = 오차(클라이언트.get_run(v.run_id))
        except MlflowException:
            e = None
        if e is not None:
            후보.append((e, int(v.version)))
    return min(후보) if 후보 else None


def 목록(클라이언트, 이름: str) -> bool:
    from mlflow.exceptions import MlflowException
    try:
        별칭들 = dict(클라이언트.get_registered_model(이름).aliases)      # {별칭: 버전}
    except MlflowException:
        print(f"모델 {이름}에 아직 올린 버전이 없습니다. make 등록 으로 올립니다.")
        return False
    줄들 = []
    for v in sorted(클라이언트.search_model_versions(f"name='{이름}'"), key=lambda v: int(v.version)):
        붙은 = ", ".join(sorted(a for a, 버전 in 별칭들.items() if str(버전) == str(v.version))) or "-"
        try:
            r = 클라이언트.get_run(v.run_id)
            이름표, 오차 = r.info.run_name or "-", (f"{r.data.metrics['MAE_분']:.3f}분" if "MAE_분" in r.data.metrics else "없음")
        except MlflowException:
            이름표, 오차 = "-", "없음"
        줄들.append([v.version, 붙은, (v.run_id or "-")[:8], 이름표, 오차, 때(v.creation_timestamp)])
    print(f"모델 {이름}의 버전 {len(줄들)}개")
    print(표(["버전", "별칭", "실행 번호", "이름표", "오차(MAE)", "올린 때"], 줄들, 오른쪽={0, 4}))
    return True


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="모델 레지스트리에 올리기, 별칭 붙이기, 목록 보기")
    ap.add_argument("--올리기", action="store_true")
    ap.add_argument("--실행", "--run", dest="실행", default=None, help="올릴 실행: 실험 목록의 차례(1, 2 …)나 실행 번호 앞 여덟 자. 비우면 오차가 가장 작은 것")
    ap.add_argument("--별칭", default=None, help="붙이거나 옮길 별칭(예: champion)")
    ap.add_argument("--버전", default=None, help="별칭이 가리킬 버전 번호. 비우면 올린 버전 가운데 오차가 가장 작은 것")
    ap.add_argument("--목록", action="store_true")
    ap.add_argument("--이름", default=None, help="레지스트리의 모델 이름(기본은 설정 파일의 등록이름)")
    ap.add_argument("--params", default="params.yaml")
    a = ap.parse_args()
    if not (a.올리기 or a.별칭 or a.목록):
        raise SystemExit("할 일을 하나 고릅니다: --올리기 [--실행 <차례나 실행 번호>],  --별칭 champion [--버전 <번호>],  --목록")
    if (a.버전 or "").strip() and not a.버전.strip().isdigit():
        raise SystemExit(f"버전은 숫자입니다. 예: make 별칭 버전=1  (받은 값: {a.버전}. 번호는 make 모델목록 의 '버전' 칸)")
    warnings.filterwarnings("ignore")
    import mlflow
    import yaml
    from mlflow.exceptions import MlflowException
    logging.getLogger("mlflow").setLevel(logging.ERROR)      # mlflow를 읽은 뒤에 낮춘다(읽을 때 제 수준으로 되돌린다)

    params = yaml.safe_load(open(a.params, encoding="utf-8"))
    이름 = a.이름 or params["추적"]["등록이름"]
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
    c = mlflow.MlflowClient()
    버전 = (a.버전 or "").strip()
    if a.올리기:
        고른, 까닭 = 실행찾기(c, params["추적"]["실험이름"], (a.실행 or "").strip() or None, 이름)
        if 오차(고른) is None:
            raise SystemExit(f"실행 {고른.info.run_id[:8]}은 도중에 멈춘 실행이라 올릴 모델이 없습니다. make 실험목록 에서 오차가 적힌 실행을 고릅니다.")
        실행 = 고른.info.run_id
        if 까닭:
            print(까닭)
        try:
            with contextlib.redirect_stderr(io.StringIO()):          # 라이브러리가 찍는 영어 두 줄을 숨긴다
                버전 = str(mlflow.register_model(f"runs:/{실행}/model", 이름).version)
        except MlflowException as e:
            raise SystemExit(f"실행 {실행[:8]}의 모델을 올리지 못했습니다: {str(e).splitlines()[0][:200]}")
        print(f"실행 {실행[:8]}의 모델을 {이름}에 올렸습니다. 붙은 번호는 버전 {버전}입니다." + ("" if a.별칭 else " 별칭은 건드리지 않았습니다."))
    if a.별칭:
        if not 버전:
            try:
                나은 = 가장나은버전(c, 이름)
            except MlflowException:
                나은 = None
            if 나은 is None:
                raise SystemExit(f"{이름}에 아직 올린 버전이 없습니다. make 등록 으로 먼저 올립니다.")
            버전 = str(나은[1])
            print(f"버전을 주지 않아, 올린 버전 가운데 오차가 가장 작은 버전을 골랐습니다(버전 {버전}, 오차 {나은[0]:.3f}분).")
        try:
            c.get_model_version(이름, 버전)
        except MlflowException:
            raise SystemExit(f"{이름}에 그런 버전이 없습니다(받은 값: {버전}). make 모델목록 으로 있는 버전을 봅니다.")
        try:
            전 = str(c.get_model_version_by_alias(이름, a.별칭).version)
        except MlflowException:
            전 = None
        c.set_registered_model_alias(이름, a.별칭, 버전)
        if 전 is None:
            print(f"별칭 {a.별칭}: 버전 {버전}에 붙였습니다.")
        elif 전 == 버전:
            print(f"별칭 {a.별칭}: 이미 버전 {버전}에 붙어 있습니다.")
        else:
            print(f"별칭 {a.별칭}: 버전 {전}에서 버전 {로(버전)} 옮겼습니다.")
        print(f"이 별칭으로 모델을 읽는 주소: models:/{이름}@{a.별칭}")
    if not 목록(c, 이름) and a.목록:
        raise SystemExit(0)
