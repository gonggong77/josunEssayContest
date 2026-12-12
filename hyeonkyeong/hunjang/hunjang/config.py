"""설정과 경로. params.yaml 하나에서 읽는다."""
import hashlib
import json
import os
from pathlib import Path

import yaml

PKG_DIR = Path(__file__).resolve().parent          # hunjang/hunjang
ROOT = PKG_DIR.parent                              # hyeonkyeong/hunjang
HK_DIR = ROOT.parent                               # hyeonkyeong
REPO = HK_DIR.parent                               # josunEssayContest (팀 저장소)
NOTEBOOK = HK_DIR / "구성스승_도식수업.ipynb"
REPO_TOOLS = REPO / "tools"
PROMPTS = ROOT / "prompts"
EXAMPLE_EVAL = HK_DIR / "평가JSON예시.json"


def load_params(path=None, overrides=None):
    global PROMPTS
    p = Path(path or os.environ.get("HUNJANG_PARAMS") or ROOT / "params.yaml")
    params = yaml.safe_load(open(p, encoding="utf-8"))
    if (p.parent / "prompts").is_dir() and p.parent != ROOT:   # 레지스트리에서 내려받은 판(data/판/<별칭>/)
        PROMPTS = p.parent / "prompts"
    info = p.parent / "판정보.json"
    if info.exists():
        meta = json.load(open(info, encoding="utf-8"))
        params["_registry_alias"], params["_registry_version"], params["_registry_run"] = meta["alias"], meta["version"], meta["run_id"]
    # 서비스 덮어쓰기(HUNJANG_OVERRIDES=yaml 파일, {"점.으로.이은.키": 값}): 레지스트리 판은 그대로 두고 서버마다 다른 값만 얹는다
    # (예: 골든 때 vLLM 포트 8003 → 서비스 8002, 평가 엔진). 코드에서 준 overrides가 그 위에 온다.
    env_over = os.environ.get("HUNJANG_OVERRIDES")
    if env_over:
        file_over = yaml.safe_load(open(env_over, encoding="utf-8")) or {}
        params["_service_overrides"] = {"file": Path(env_over).name, "keys": sorted(file_over)}
        overrides = {**file_over, **(overrides or {})}
    for dotted, value in (overrides or {}).items():   # 예: {"모델.backend": "ollama"}
        cur = params
        keys = dotted.split(".")
        for k in keys[:-1]:
            cur = cur.setdefault(k, {})
        cur[keys[-1]] = value
    env_backend = os.environ.get("HUNJANG_BACKEND")
    if env_backend and not (overrides and "모델.backend" in overrides):
        params["모델"]["backend"] = env_backend
    return params


def env(name):
    """환경 변수 → 없으면 저장소 루트 .env 에서 읽는다(키 값은 로그에 남기지 않는다)."""
    v = os.environ.get(name)
    if v:
        return v
    p = REPO / ".env"
    if p.exists():
        for line in open(p, encoding="utf-8-sig"):
            k, sep, val = line.partition("=")
            if sep and k.strip() == name:
                return val.strip().strip('"').strip("'") or None
    return None


def params_hash(params):
    return hashlib.sha256(json.dumps(params, ensure_ascii=False, sort_keys=True).encode()).hexdigest()[:12]


def prompt_path(name, version):
    """prompts/{name}_{version}.txt. 레지스트리 판(data/판/<별칭>/prompts)에 없으면 저장소 prompts/에서 찾는다
    (예: 도식 정답지 diagram_key_v1 은 버전을 따로 두어 예전 판에는 담기지 않았다)."""
    f = PROMPTS / f"{name}_{version}.txt"
    return f if f.exists() else ROOT / "prompts" / f.name


def load_prompt(name, version):
    """prompts/{name}_{version}.txt"""
    return prompt_path(name, version).read_text(encoding="utf-8")


def file_hash(path):
    p = Path(path)
    return hashlib.sha256(p.read_bytes()).hexdigest()[:12] if p.exists() else None


def prompt_hash(version):
    h = hashlib.sha256()
    for f in sorted(PROMPTS.glob(f"*_{version}.txt")):
        h.update(f.name.encode()); h.update(f.read_bytes())
    return h.hexdigest()[:12]
