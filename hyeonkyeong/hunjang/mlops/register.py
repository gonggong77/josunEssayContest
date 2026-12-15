"""모델 레지스트리(MLflow): 골든게이트를 통과한 훈장님 '판'을 올리고, 별칭(champion)을 붙이고, 내려받는다.
수업 킷 도구/등록.py 와 같은 흐름. 레지스트리 이름은 params.yaml 추적.등록이름(hunjang).

  python mlops/register.py --올리기                  초록불 실행 중 아직 안 올린 가장 좋은 실행을 올린다(새 버전 번호)
  python mlops/register.py --올리기 --실행 0123abcd   그 실행을 올린다
  python mlops/register.py --별칭 champion --승인 현경 [--버전 2]   별칭을 붙이고 승인자를 남긴다(버전 없으면 가장 좋은 버전)
  python mlops/register.py --목록
  python mlops/register.py --내려받기 champion       data/판/champion/ 에 params.yaml·prompts 를 받는다 → 서버: HUNJANG_PARAMS=data/판/champion/params.yaml
"""
import argparse
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))
from hunjang import config  # noqa: E402


def 멈춤(msg):
    raise SystemExit(f"멈춤: {msg}")


def score(run):
    m = run.data.metrics
    return (m.get("자동체크_통과율", 0), m.get("말투_채점관_평균", m.get("말투_평균", 0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--올리기", action="store_true")
    ap.add_argument("--실행", default=None)
    ap.add_argument("--별칭", default=None)
    ap.add_argument("--버전", default=None)
    ap.add_argument("--승인", default=None, help="승인한 사람 이름(별칭을 붙일 때 필수)")
    ap.add_argument("--기준판", default=None, help="--올리기 때 실험 덮어쓰기를 되돌릴 기준 params.yaml(보통 data/판/champion/params.yaml)")
    ap.add_argument("--남길", default=None, help="되돌리지 않고 실험 값으로 남길 키, 쉼표로(예: 추적.골든셋)")
    ap.add_argument("--목록", action="store_true")
    ap.add_argument("--내려받기", default=None, help="별칭 이름(예: champion)")
    a = ap.parse_args()
    params = config.load_params()
    try:
        import mlflow
        from mlflow import MlflowClient
    except ImportError:
        멈춤("mlflow 가 없습니다. pip install mlflow-skinny")
    mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
    name, exp_name = params["추적"]["등록이름"], params["추적"]["실험이름"]
    c = MlflowClient()

    if a.올리기:
        exp = c.get_experiment_by_name(exp_name)
        if not exp:
            멈춤(f"실험 '{exp_name}' 이 없습니다. python mlops/eval_golden.py 를 먼저 돌립니다.")
        runs = c.search_runs([exp.experiment_id], "tags.종류 = '골든게이트'", order_by=["attributes.start_time DESC"], max_results=200)
        try:
            done = {v.run_id for v in c.search_model_versions(f"name='{name}'")}
        except Exception:  # noqa: BLE001
            done = set()
        if a.실행:
            cand = [r for r in runs if r.info.run_id.startswith(a.실행)]
            if len(cand) != 1:
                멈춤(f"실행 {a.실행} 을 하나로 찾지 못했습니다({len(cand)}개).")
            run = cand[0]
        else:
            cand = [r for r in runs if r.data.tags.get("초록불") == "True" and r.info.run_id not in done]
            if not cand:
                멈춤("올릴 초록불 실행이 없습니다(골든게이트를 통과한 실행만 올립니다).")
            run = max(cand, key=score)
        art = mlflow.artifacts.download_artifacts(run_id=run.info.run_id, artifact_path="params.json")
        p = json.load(open(art, encoding="utf-8"))
        if a.기준판:   # 실험 때만 얹은 덮어쓰기(터널 주소·목업 등)는 기준 판 값으로 되돌리고, --남길 키만 실험 값으로 둔다
            import yaml
            기준 = yaml.safe_load(open(a.기준판, encoding="utf-8"))
            남길 = set(filter(None, (a.남길 or "").split(",")))
            for 키 in (p.get("_service_overrides") or {}).get("keys", []):
                if 키 in 남길:
                    continue
                *길, 끝 = 키.split(".")
                원, 새 = 기준, p
                for k in 길:
                    원, 새 = (원 or {}).get(k), 새.setdefault(k, {})
                if isinstance(원, dict) and 끝 in 원:
                    새[끝] = 원[끝]
                else:
                    새.pop(끝, None)
                print(f"  판에서 되돌림: {키} → {새.get(끝, '(없음)')!r}")
            p["_service_overrides"] = {"되돌림_기준판": str(a.기준판), "남긴_키": sorted(남길)}
        v = p["프롬프트"]["버전"]
        tmp = Path(tempfile.mkdtemp())
        import yaml
        (tmp / "params.yaml").write_text(yaml.safe_dump(p, allow_unicode=True, sort_keys=False), encoding="utf-8")
        (tmp / "prompts").mkdir()
        for f in (ROOT / "prompts").glob(f"*_{v}.txt"):
            shutil.copy(f, tmp / "prompts" / f.name)
        dk = ROOT / "prompts" / f"diagram_key_{(p.get('도식정답지') or {}).get('프롬프트', 'v1')}.txt"   # 도식 정답지는 버전이 따로다
        if dk.exists():
            shutil.copy(dk, tmp / "prompts" / dk.name)
        from hunjang_pyfunc import HunjangPan
        with mlflow.start_run(run_id=run.info.run_id):
            info = mlflow.pyfunc.log_model(name="hunjang_pan", python_model=HunjangPan(),
                                           artifacts={"params": str(tmp / "params.yaml"), "prompts": str(tmp / "prompts")},
                                           code_paths=[str(ROOT / "hunjang")], pip_requirements=["pyyaml", "mlflow-skinny"])
        mv = mlflow.register_model(info.model_uri, name)
        c.set_model_version_tag(name, mv.version, "prompt_version", v)
        c.set_model_version_tag(name, mv.version, "llm_backend", p["모델"]["backend"])
        c.set_model_version_tag(name, mv.version, "adapter", str(p["모델"].get("adapter")))
        print(f"올렸습니다: {name} 버전 {mv.version} ← 실행 {run.info.run_id[:8]} ({run.info.run_name}), 통과율 {score(run)[0]:.0%}, 말투 {score(run)[1]:.2f}")

    if a.별칭:
        if not a.승인:
            멈춤("별칭을 옮기는 것은 배포 결정입니다. --승인 이름 을 붙입니다.")
        vers = c.search_model_versions(f"name='{name}'")
        if not vers:
            멈춤("올린 버전이 없습니다. --올리기 를 먼저 합니다.")
        if a.버전:
            ver = str(a.버전)
        else:
            ver = max(vers, key=lambda v: (score(c.get_run(v.run_id)), int(v.version))).version
        c.set_registered_model_alias(name, a.별칭, ver)
        c.set_model_version_tag(name, ver, f"승인_{a.별칭}", a.승인)
        print(f"별칭 {a.별칭} → {name} 버전 {ver} (승인: {a.승인})")

    if a.목록 or not (a.올리기 or a.별칭 or a.내려받기):
        try:
            aliases = c.get_registered_model(name).aliases
        except Exception:  # noqa: BLE001
            멈춤(f"모델 {name} 에 올린 버전이 없습니다.")
        print(f"{'버전':<5}{'별칭':<12}{'실행':<10}{'프롬프트':<8}{'모델':<8}{'통과율':>7}{'말투':>6}  승인")
        for v in sorted(c.search_model_versions(f"name='{name}'"), key=lambda v: int(v.version)):
            r = c.get_run(v.run_id)
            al = ",".join(k for k, x in aliases.items() if str(x) == str(v.version)) or "-"
            s = score(r)
            ok = ",".join(f"{k[3:]}:{x}" for k, x in v.tags.items() if k.startswith("승인_")) or "-"
            print(f"{v.version:<5}{al:<12}{v.run_id[:8]:<10}{v.tags.get('prompt_version', '-'):<8}{v.tags.get('llm_backend', '-'):<8}{s[0]:>7.0%}{s[1]:>6.2f}  {ok}")

    if a.내려받기:
        mv = c.get_model_version_by_alias(name, a.내려받기)
        dst = ROOT / "data" / "판" / a.내려받기
        if dst.exists():
            shutil.rmtree(dst)
        local = mlflow.artifacts.download_artifacts(f"models:/{name}@{a.내려받기}")
        src = Path(local) / "artifacts"
        dst.mkdir(parents=True)
        shutil.copy(src / "params.yaml", dst / "params.yaml")
        shutil.copytree(src / "prompts", dst / "prompts")
        meta = {"name": name, "alias": a.내려받기, "version": mv.version, "run_id": mv.run_id}
        (dst / "판정보.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"내려받았습니다: {name}@{a.내려받기} = 버전 {mv.version} → {dst}\n서버: HUNJANG_PARAMS={dst / 'params.yaml'} uvicorn api.app:app --port 8000")


if __name__ == "__main__":
    main()
