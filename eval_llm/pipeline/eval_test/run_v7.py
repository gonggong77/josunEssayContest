"""시험 100편 평가 (확정 프롬프트: pipeline_v7 = 3-5만 v7, 나머지 항목은 v5와 같음).
사용: python -X utf8 eval_test/run_v7.py <모델태그: base|ft|cookie> <실행이름: A|B> [최대편수]
결과: eval_test/results/v7<태그>_<실행이름>/<id>.json (있으면 건너뜀 → 이어하기)
B는 시드만 달라 재현율 측정용(run_v3.py와 같은 시드 규칙: A=0, B=77)."""
import json
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import pipeline_v7 as P  # noqa: E402

MODELS = {
    "base": "ax4light-base:q4_k_m",          # 공식 원본 → GGUF → 일반 q4_k_m, 공식 템플릿 (주 기준선)
    "ft": "ax4light-ft-main150:q4_k_m",      # 파인튜닝(main150) → 같은 변환
    "cookie": "cookieshake/a.x-4.0-light-imatrix:q4_k_m",  # 참고 기준선 (v3와 같은 모델)
}
HERE = Path(__file__).parent
tag, ns = sys.argv[1], sys.argv[2]
limit = int(sys.argv[3]) if len(sys.argv) > 3 else None
sample = json.loads((HERE / "sample_list_v3.json").read_text(encoding="utf8"))
ids = sample["main100"][:limit]
out_dir = HERE / "results" / f"v7{tag}_{ns}"
out_dir.mkdir(parents=True, exist_ok=True)
llm = P.LLM(HERE / "cache" / f"v7{tag}_{ns}", seed_base={"A": 0, "B": 77}[ns], model=MODELS[tag])
print("model", MODELS[tag], "prompt", P.PROMPT_VERSION, flush=True)

for k, eid in enumerate(ids, 1):
    f = out_dir / f"{eid}.json"
    if f.exists():
        continue
    d = json.loads(Path(P.ROOT).joinpath(sample["paths"][eid]).read_text(encoding="utf8"))
    essay = dict(id=eid, prompt=d["info"]["essay_prompt"], paragraphs=[p["paragraph_txt"] for p in d["paragraph"]])
    t0 = time.time()
    r = P.evaluate(essay, llm)
    r["총초"] = round(time.time() - t0, 1)
    r["모델"] = MODELS[tag]
    f.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf8")
    sc = {n: v.get("score") for n, v in r["항목"].items()}
    print(f"[{k}/{len(ids)}] {eid} {r['총초']}s 호출{llm.calls}(캐시{llm.cache_hits}) {sc}", flush=True)
