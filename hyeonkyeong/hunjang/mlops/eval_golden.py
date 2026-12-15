"""골든셋 게이트(수업 킷 본보기 llm/eval_golden.py 를 훈장님에 맞춘 것).

골든셋(v1: 24건 + 다중 턴 6건)을 가상 학생과 끝까지 돌려 자동 체크 6종 + 말투(1~5)를 매기고,
통과 기준(params.yaml 추적.통과기준)을 넘으면 초록불(종료 코드 0), 아니면 빨간불(1). 결과는 MLflow에 실행(run) 하나로 남긴다.

  python mlops/eval_golden.py                                  params.yaml 그대로(기본 mock)
  python mlops/eval_golden.py --backend ollama --이름표 "프롬프트 v1, A.X q4"
  python mlops/eval_golden.py --prompt v2 --장부없이            MLflow 없이 화면에만
  python mlops/eval_golden.py --채점관 exaone3.5:2.4b           말투를 Ollama 채점관 모델로도 매김
"""
import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))
from golden_runner import check_case, run_case, tone_score  # noqa: E402
from hunjang import config  # noqa: E402
from hunjang.service import Runtime  # noqa: E402

CHECKS = ["진단_정확도", "스승_연결", "맞춤법_일치", "도식_정답지_형식", "표현스승_페르소나", "흐름",
          "반복_없음", "이상한_글자_없음", "말투_섞임_없음", "분량_짧은_훈수",
          "답_이어받기", "힌트_단계", "틀린답_바로잡기", "메모_연계"]   # 뒤 4종은 다중 턴 대본(G25~)에만(v5)


def judge_tone(url, model, state):
    """채점관 모델에게 말투(읽기 쉬운 사극풍, 스승별 결)를 1~5로 묻는다."""
    lines = [f"[{m.get('speaker')}] {m['content']}" for m in state.get("messages", []) if m["role"] == "assistant" and (m.get("content") or "").strip()]
    ask = ("다음은 청소년 논술 학습 앱의 '훈장님'(사극풍 하게체)과 '표현 스승'(사극풍 하오체)의 말이다. "
           "말투가 (1) 사극풍을 지키는지 (2) 청소년이 읽기 쉬운지 (3) 스승마다 결이 다른지를 보고 1~5점 하나로 매겨라. "
           '반드시 JSON 한 줄: {"점수": 숫자}\n\n' + "\n".join(lines)[:6000])
    body = json.dumps({"model": model, "stream": False, "options": {"temperature": 0},
                       "messages": [{"role": "user", "content": ask}]}).encode()
    req = urllib.request.Request(f"{url}/api/chat", data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            m = re.search(r"\{.*?\}", json.load(r)["message"]["content"], re.S)
        return float(json.loads(m.group(0))["점수"])
    except Exception:  # noqa: BLE001
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--params", default=None)
    ap.add_argument("--backend", default=None, help="mock | ollama | openai")
    ap.add_argument("--prompt", default=None, help="프롬프트 판(예: v2)")
    ap.add_argument("--tool_mode", default=None)
    ap.add_argument("--adapter", default=None, help="LoRA 어댑터 판(계보 기록용)")
    ap.add_argument("--골든", default=None)
    ap.add_argument("--ids", default=None, help="G01,G05 처럼 일부만")
    ap.add_argument("--이름표", default=None)
    ap.add_argument("--채점관", default=None, help="Ollama 채점관 모델 이름(없으면 휴리스틱 말투 점수만)")
    ap.add_argument("--장부없이", action="store_true")
    a = ap.parse_args()

    ov = {}
    if a.backend: ov["모델.backend"] = a.backend
    if a.prompt: ov["프롬프트.버전"] = a.prompt
    if a.tool_mode: ov["모델.tool_mode"] = a.tool_mode
    if a.adapter: ov["모델.adapter"] = a.adapter
    params = config.load_params(a.params, ov)
    gpath = Path(a.골든 or ROOT / params["추적"]["골든셋"])
    blob = gpath.read_bytes()
    golden = json.loads(blob)
    cases = golden["cases"]
    if a.ids:
        want = set(a.ids.split(","))
        cases = [c for c in cases if c["id"] in want]

    rt = Runtime(params, db_path=":memory:")
    ver = rt.version()
    print(f"훈장님 판 {ver['hunjang_version']} · 프롬프트 {ver['prompt_version']} · 모델 {ver['llm_backend']}({ver['model']}) · 골든 {gpath.name} {len(cases)}건")
    print(f"{'#':<4}{'상황':<16}" + "".join(f"{c[:6]:<8}" for c in CHECKS) + f"{'말투':>5} {'초':>6}")
    rows, t0 = [], time.time()
    for c in cases:
        run = run_case(rt, c)
        res = check_case(c, run)
        res = {k: res.get(k, {"pass": None}) for k in CHECKS}
        tone = tone_score(run["state"])
        jt = judge_tone(params["모델"]["ollama"]["url"], a.채점관, run["state"]) if a.채점관 else None
        sym = lambda v: "-" if v is None else ("○" if v else "×")  # noqa: E731
        print(f"{c['id']:<4}{c['name'][:14]:<16}" + "".join(f"{sym(res[k]['pass']):<8}" for k in CHECKS) +
              f"{tone or 0:>5.2f} {run['elapsed_s']:>6.1f}" + (f"  !{run['error']}" if run["error"] else ""))
        rows.append({"id": c["id"], "name": c["name"], "checks": res, "tone": tone, "tone_judge": jt,
                     "latency_ms": run["latency_ms"], "error": run["error"],
                     "resampled": sum(t.get("resampled", 0) for t in run["state"].get("trace", [])),
                     "transcript": [{"speaker": m.get("speaker"), "role": m["role"], "content": m.get("content"),
                                     **({"raw": m["raw"]} if "raw" in m else {}),
                                     "tool_calls": [{"name": x["name"], "arguments": x["arguments"]} for x in m.get("tool_calls") or []]}
                                    for m in run["state"].get("messages", [])]})

    metrics = {}
    for k in CHECKS:
        vals = [r["checks"][k]["pass"] for r in rows if r["checks"][k]["pass"] is not None]
        metrics[f"체크_{k}"] = sum(vals) / len(vals) if vals else 1.0
    all_pass = [all(r["checks"][k]["pass"] is not False for k in CHECKS) for r in rows]
    metrics["자동체크_통과율"] = sum(all_pass) / len(rows)
    base = [ok for ok, c in zip(all_pass, cases) if not c.get("multiturn")]   # v4 이전과 견줄 기존 24건
    metrics["자동체크_통과율_기존"] = sum(base) / len(base) if base else 1.0
    multi = [ok for ok, c in zip(all_pass, cases) if c.get("multiturn")]
    if multi:
        metrics["자동체크_통과율_다중턴"] = sum(multi) / len(multi)
    tones = [r["tone"] for r in rows if r["tone"] is not None]
    metrics["말투_평균"] = round(sum(tones) / len(tones), 3) if tones else 0
    jts = [r["tone_judge"] for r in rows if r["tone_judge"] is not None]
    if jts:
        metrics["말투_채점관_평균"] = round(sum(jts) / len(jts), 3)
    lat = sorted(x for r in rows for x in r["latency_ms"])
    if lat:
        metrics["턴_지연_p50_ms"] = lat[len(lat) // 2]
        metrics["턴_지연_p95_ms"] = lat[min(len(lat) - 1, int(len(lat) * 0.95))]
    sp = [r["checks"].get("맞춤법_일치") or {} for r in rows]
    metrics["표현스승_직접쓴쌍_수"] = sum(len(c.get("self_written") or []) for c in sp)    # 0이어야 [오류N]을 제대로 배운 것
    metrics["표현스승_뺀줄_수"] = sum(len(c.get("fill_dropped") or []) for c in sp)        # 없는 번호를 써서 서버가 뺀 줄
    for k in ("announce_filled", "plan_filled", "selected_items_filled", "lesson_id_filled"):   # 모델 실수를 서버가 메운 횟수
        metrics[f"서버채움_{k}"] = sum(1 for r in rows for m in r["transcript"] if m["role"] == "tool" and f'"{k}"' in (m["content"] or ""))
    metrics["다시뽑기_수"] = sum(r["resampled"] for r in rows)   # 앞선 말 되풀이로 다시 뽑은 횟수
    metrics["도구오류_수"] =sum(1 for r in rows for m in r["transcript"] if m["role"] == "tool" and '"error"' in (m["content"] or ""))
    th = params["추적"]["통과기준"]
    tone_for_gate = metrics.get("말투_채점관_평균", metrics["말투_평균"])
    green = metrics["자동체크_통과율"] >= th["자동체크_통과율"] and tone_for_gate >= th["말투_평균"]

    out_dir = ROOT / "data" / "평가"
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / f"골든_{ver['hunjang_version']}_{ver['prompt_version']}_{ver['llm_backend']}_{time.strftime('%m%d_%H%M%S')}.json"
    json.dump({"version": ver, "metrics": metrics, "green": green, "rows": rows}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"\n자동체크 통과 {sum(all_pass)}/{len(rows)} = {metrics['자동체크_통과율']:.0%} · 말투 {tone_for_gate:.2f} "
          f"(기준 {th['자동체크_통과율']:.0%} / {th['말투_평균']}) · {time.time() - t0:.0f}초 → {'초록불' if green else '빨간불'}  {out}")
    for k in CHECKS:
        print(f"  {k:<12} {metrics[f'체크_{k}']:.0%}")

    if not a.장부없이:
        try:
            import mlflow
            mlflow.set_tracking_uri(os.environ.get("MLFLOW_TRACKING_URI", params["추적"]["서버"]))
            mlflow.set_experiment(params["추적"]["실험이름"])
            name = a.이름표 or f"골든게이트 {ver['prompt_version']} {ver['llm_backend']}"
            with mlflow.start_run(run_name=name) as run:
                mlflow.log_params({"판이름": ver["hunjang_version"], "prompt_version": ver["prompt_version"], "prompt_hash": ver["prompt_hash"],
                                   "llm_backend": ver["llm_backend"], "model": ver["model"], "tool_mode": ver["tool_mode"],
                                   "adapter": ver["adapter"], "params_hash": ver["params_hash"], "golden": gpath.name,
                                   "golden_sha": hashlib.sha256(blob).hexdigest()[:12], "golden_n": len(rows), "채점관": a.채점관})
                mlflow.log_metrics({k: float(v) for k, v in metrics.items()})
                # --ids로 일부만 돌린 실행은 종류를 따로 둔다: register.py --올리기가 고르는 '골든게이트'에 섞이지 않게
                mlflow.set_tags({"초록불": str(green), "종류": "골든게이트(일부)" if a.ids else "골든게이트"})
                mlflow.log_artifact(str(out))
                for f in sorted((ROOT / "prompts").glob(f"*_{ver['prompt_version']}.txt")):
                    mlflow.log_artifact(str(f), "prompts")
                mlflow.log_dict(params, "params.json")
            print(f"장부(MLflow)에 기록했습니다: 실험 '{params['추적']['실험이름']}', 실행 {run.info.run_id[:8]}")
        except Exception as e:  # noqa: BLE001
            print(f"장부 기록 실패(무시): {type(e).__name__}: {e}")
    sys.exit(0 if green else 1)


if __name__ == "__main__":
    main()
