"""문제생성을 vLLM 경로(QG_MODE=vllm, 앱과 같은 길)로 시험한다: 요청 판단(judge) 81건 + 생성 30세트.

judge.py·eval_gen.py와 같은 프롬프트·같은 채점이고, 모델 호출만 vLLM(OpenAI 호환)으로 바꿨다.
  - 판단: 원본 모델(VLLM_BASE_NAME, 기본 skt/A.X-4.0-Light), 탐욕, 최대 180토큰 (judge.py와 같음)
  - 생성: 어댑터(QG_LORA_NAME, 기본 qg-lora), 탐욕, 최대 120토큰 (eval_gen.py와 같음)
vLLM 본체가 bf16인지 4비트인지 비교할 때 쓴다(2026-12-15).

사용(서버, ~/josun/question_gen): python ft/eval_vllm.py --tag vllm_bf16 [--news-cache news_cache_bak_20261209.json]
결과: runs/ax_qg_v1/eval_{tag}.jsonl, eval_{tag}_summary.json, judge_{tag}.jsonl
"""
import argparse, json, os, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
os.environ.setdefault("NEWS_OFFLINE", "1")
import eval_gen as G  # noqa: E402
import judge as J  # noqa: E402
from qg_service import vllm_chat  # noqa: E402

URL = os.environ.get("VLLM_URL", "http://127.0.0.1:8002/v1")
BASE = os.environ.get("VLLM_BASE_NAME", "skt/A.X-4.0-Light")
LORA = os.environ.get("QG_LORA_NAME", "qg-lora")


def run_judge(tag, out_dir):
    rows, memo = [], {}
    for c in J.load_cases():
        prev_kw = memo.get(c["group"], "")
        user = f"[현재 카테고리: {c['category']}]\n" + (f"[메모] 직전 키워드: {prev_kw}\n" if prev_kw else "") + f"[요청] {c['user']}"
        t0 = time.time()
        raw = vllm_chat(URL, BASE, [{"role": "system", "content": J.SYSTEM}, {"role": "user", "content": user}], 180).strip()
        sec = time.time() - t0
        p = J.parse(raw)
        res = J.apply_code_rules(p, c["category"], c["user"]) if p else None
        if res and res["keyword"]:
            memo[c["group"]] = res["keyword"]
        rows.append({**c, "raw": raw, "parsed": p, "result": res, "seconds": round(sec, 2)})
    with open(Path(out_dir) / f"judge_{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    score = {k: [0, 0] for k in ["json", "category", "fit", "news", "difficulty", "everyday"]}
    fails = []
    for r in rows:
        score["json"][1] += 1
        if not r["result"]:
            fails.append(f"{r['id']} json {r['raw'][:80]}")
            continue
        score["json"][0] += 1
        e, res = r["expect"], r["result"]
        for k in ["category", "fit", "news", "difficulty", "everyday"]:
            if e.get(k) is None:
                continue
            ok = res[k] in e[k] if k == "category" else res[k] == e[k]
            score[k][1] += 1; score[k][0] += ok
            if not ok:
                fails.append(f"{r['id']} {k} {r['category']} | {r['user']} → {res[k]} (기대 {e[k]})")
    return {k: f"{x}/{n}" for k, (x, n) in score.items()}, round(statistics.mean(r["seconds"] for r in rows), 2), fails


def run_gen(tag, out_dir, csv_path):
    sets, train_qs = G.build_sets(csv_path)
    rows = []
    for s in sets:
        msgs = G.F.messages(s["category"], s.get("keyword", ""), s.get("title", ""), s.get("summary", ""))
        t0 = time.time()
        raw = vllm_chat(URL, LORA, msgs, 120).strip()
        sec = time.time() - t0
        qs = G.F.parse_answer(raw)
        rows.append({**{k: s[k] for k in ("id", "type", "category", "keyword")}, "title": s.get("title", ""), "raw": raw,
                     "questions": qs, "n_ok": len(qs) == 2, "check": [G.tf.check(q) for q in qs],
                     "copied_from_train": [any(q.replace(" ", "") == t.replace(" ", "") for t in train_qs) for q in qs],
                     "seconds": round(sec, 2)})
    with open(Path(out_dir) / f"eval_{tag}.jsonl", "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    return {"two_questions": f"{sum(r['n_ok'] for r in rows)}/{len(rows)}",
            "check_fail": sum(bool(x) for r in rows for x in r["check"]),
            "copied_from_train": sum(sum(r["copied_from_train"]) for r in rows),
            "sec_per_set": round(statistics.mean(r["seconds"] for r in rows), 2)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tag", required=True)
    ap.add_argument("--csv", default="학습용_논제_통합_1100.csv")
    ap.add_argument("--out_dir", default="runs/ax_qg_v1")
    ap.add_argument("--news-cache")
    a = ap.parse_args()
    if a.news_cache:
        G.policy_news.CACHE = Path(a.news_cache)
    judge, jsec, fails = run_judge(a.tag, a.out_dir)
    gen = run_gen(a.tag, a.out_dir, a.csv)
    summary = {"tag": a.tag, "url": URL, "judge": judge, "judge_sec": jsec, "judge_fails": fails, "gen": gen}
    (Path(a.out_dir) / f"eval_{a.tag}_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
