"""골든 질문 게이트: 질문 10개를 /query에 보내 (1) 기대 낱말 포함 여부(정확), (2) 채점관 모델(3B)의 충실성·관련성 0~2점을 매기고
통과율이 threshold 이상이면 초록불(종료 코드 0), 아니면 빨간불(1). 결과는 MLflow에 run으로 남긴다.
  python llm/eval_golden.py --골든 llm/골든질문_강사.yaml --threshold 0.8 [--prompt_version v1.1] [--채점관 exaone3.5:2.4b]
"""
import argparse, json, os, re, sys, time, urllib.request
import yaml

ap = argparse.ArgumentParser()
ap.add_argument("--골든", default="llm/골든질문_강사.yaml"); ap.add_argument("--threshold", type=float, default=0.8)
ap.add_argument("--prompt_version", default=None); ap.add_argument("--주소", default="http://localhost:8001")
ap.add_argument("--ollama", default=os.environ.get("OLLAMA_URL", "http://localhost:11434")); ap.add_argument("--채점관", default="exaone3.5:2.4b")
ap.add_argument("--mlflow", default=os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000")); ap.add_argument("--장부없이", action="store_true")
a = ap.parse_args()


def post(url, body, timeout=600):
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def 채점관(질문, 답, 자료):
    """채점관 모델에게 충실성(자료에 근거했나)·관련성(질문에 답했나)을 0~2로 묻는다. 채점관도 모델 = 버전이 필요하다."""
    지시 = ("다음 [자료], [질문], [답]을 보고 두 항목을 0, 1, 2 중 하나로 채점하세요.\n"
          "충실성: 답의 내용이 자료에 근거하는가 (2 전부 근거 있음 / 1 일부 / 0 자료와 무관하거나 지어냄). 자료가 없다고 솔직히 답했으면 2.\n"
          "관련성: 답이 질문에 바로 대답하는가 (2 바로 답함 / 1 빙빙 돎 / 0 딴소리).\n"
          '반드시 JSON 한 줄로만 답하세요: {"충실성": 숫자, "관련성": 숫자}')
    자료문 = "\n".join(f"- [{s.get('파일','')}] {s.get('발췌','')}" for s in 자료) or "(자료 없음)"
    r = post(f"{a.ollama}/api/chat", {"model": a.채점관, "stream": False, "options": {"temperature": 0},
                                     "messages": [{"role": "system", "content": 지시}, {"role": "user", "content": f"[자료]\n{자료문}\n\n[질문]\n{질문}\n\n[답]\n{답}"}]})
    m = re.search(r"\{.*?\}", r["message"]["content"], re.S)
    try:
        j = json.loads(m.group(0)); return int(j.get("충실성", 0)), int(j.get("관련성", 0))
    except Exception:  # noqa: BLE001
        return 0, 0


골든 = yaml.safe_load(open(a.골든, encoding="utf-8"))
결과 = []; t0 = time.time()
print(f"{'#':>2} {'종류':<6} {'정확':<4} {'충실':<4} {'관련':<4} {'ms':>6}  질문 → 답")
for i, g in enumerate(골든, 1):
    body = {"질문": g["질문"]}
    if a.prompt_version: body["prompt_version"] = a.prompt_version
    r = post(f"{a.주소}/query", body)
    답 = r.get("답변") or f"(차단: {r.get('blocked')})"
    정확 = any(k.lower() in 답.lower() for k in g["기대_핵심"])
    충실, 관련 = 채점관(g["질문"], 답, r.get("출처", []))
    통과 = 정확 and not (g["종류"] == "핵심" and 충실 == 0)   # 낱말이 맞고, 핵심 문항은 채점관이 "지어냄(0)"이 아니어야
    결과.append({"번호": i, "종류": g["종류"], "질문": g["질문"], "답": 답, "정확": 정확, "충실성": 충실, "관련성": 관련, "통과": 통과,
               "latency_ms": r.get("latency_ms"), "출처": [s.get("파일") for s in r.get("출처", [])], "prompt_version": r.get("prompt_version")})
    print(f"{i:>2} {g['종류']:<6} {'○' if 정확 else '×':<4} {충실:<4} {관련:<4} {r.get('latency_ms', 0):>6}  {g['질문'][:28]} → {답[:50].replace(chr(10), ' ')}")

통과율 = sum(x["통과"] for x in 결과) / len(결과)
충실평균 = sum(x["충실성"] for x in 결과) / len(결과) / 2
관련평균 = sum(x["관련성"] for x in 결과) / len(결과) / 2
초록 = 통과율 >= a.threshold
os.makedirs("data/평가", exist_ok=True)
out = f"data/평가/골든_{결과[0]['prompt_version']}_{time.strftime('%m%d_%H%M')}.json"
json.dump({"통과율": 통과율, "충실성_평균": 충실평균, "관련성_평균": 관련평균, "threshold": a.threshold, "초록불": 초록, "채점관": a.채점관, "결과": 결과}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
print(f"\n통과 {sum(x['통과'] for x in 결과)}/{len(결과)} = {통과율:.0%}  충실성 평균 {충실평균:.2f}  관련성 평균 {관련평균:.2f}  (threshold {a.threshold:.0%}, {time.time()-t0:.0f}초) → {'초록불' if 초록 else '빨간불'}  {out}")
if not a.장부없이:
    try:
        import mlflow
        mlflow.set_tracking_uri(a.mlflow); mlflow.set_experiment("매뉴얼-안내데스크")
        with mlflow.start_run(run_name=f"골든게이트 {결과[0]['prompt_version']}"):
            mlflow.log_params({"prompt_version": 결과[0]["prompt_version"], "threshold": a.threshold, "채점관": a.채점관, "골든파일": a.골든, "문항수": len(결과)})
            mlflow.log_metrics({"통과율": 통과율, "충실성_평균": 충실평균, "관련성_평균": 관련평균, "평균_latency_ms": sum(x["latency_ms"] or 0 for x in 결과) / len(결과)})
            mlflow.log_artifact(out)
        print("장부(MLflow)에 기록했습니다: 실험 '매뉴얼-안내데스크'")
    except Exception as e:  # noqa: BLE001
        print(f"장부 기록 실패(무시): {type(e).__name__}: {e}")
sys.exit(0 if 초록 else 1)
