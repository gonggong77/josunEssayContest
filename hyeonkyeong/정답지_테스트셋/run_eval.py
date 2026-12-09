"""테스트셋 30편에 정답지 생성을 돌리고 gold_v0.json과 비교해 채점한다.

사용: python run_eval.py [--ids T01,T02] [--max-tries 3] [--out results_v0.json]
- 모델 출력은 results_v0.json에 그대로 남긴다(채점만 다시 하려면 --rescore).
- 채점 기준(설계서 §4): 노드 일치 = 같은 역할 + 문장 집합이 겹침(1:1 탐욕 매칭, 겹침 큰 순),
  간선 일치 = 일치한 두 노드 사이의 target 관계가 정답과 같음.
"""
import argparse, json, sys, time, urllib.request
from pathlib import Path

HERE = Path(__file__).parent
NB = HERE.parent / "구성스승_도식수업.ipynb"


def load_nb_namespace():
    nb = json.load(open(NB, encoding="utf-8"))
    ns = {"json": json, "urllib": urllib, "__name__": "gusung"}
    exec("import json, re, random, urllib.request, dataclasses, typing", ns)
    wanted = ("ALLOWED_EDGES =", "def validate_answer_key", "ROLE_PREFIX =")
    for c in nb["cells"]:
        src = "".join(c["source"])
        if c["cell_type"] == "code" and any(w in src for w in wanted):
            exec(src, ns)
    return ns


def jaccard(a, b):
    a, b = set(a), set(b)
    return len(a & b) / len(a | b) if a | b else 0.0


def match_nodes(gold_nodes, pred_nodes):
    """역할이 같고 문장이 겹치는 쌍을 겹침 큰 순으로 1:1 매칭. 반환 {gold id: pred id}"""
    pairs = []
    for g in gold_nodes:
        for p in pred_nodes:
            if g["role"] == p["role"]:
                j = jaccard(g["sentences"], p["sentences"])
                if j > 0:
                    pairs.append((j, g["id"], p["id"]))
    pairs.sort(key=lambda x: -x[0])
    mg, mp = {}, set()
    for j, g, p in pairs:
        if g not in mg and p not in mp:
            mg[g] = p
            mp.add(p)
    return mg


def score_item(gold_nodes, pred_nodes):
    m = match_nodes(gold_nodes, pred_nodes)
    g_by = {n["id"]: n for n in gold_nodes}
    p_by = {n["id"]: n for n in pred_nodes}
    g_edges = {(n["id"], n["target"]) for n in gold_nodes if n.get("target")}
    p_edges = {(n["id"], n["target"]) for n in pred_nodes if n.get("target") in p_by}
    inv = {p: g for g, p in m.items()}
    p_edges_in_g = {(inv.get(a), inv.get(b)) for a, b in p_edges}
    edge_hit = len({e for e in g_edges if e in p_edges_in_g})
    return {
        "g_nodes": len(gold_nodes), "p_nodes": len(pred_nodes), "node_hit": len(m),
        "g_edges": len(g_edges), "p_edges": len(p_edges), "edge_hit": edge_hit,
        "exact": len(m) == len(gold_nodes) == len(pred_nodes) and edge_hit == len(g_edges) == len(p_edges),
        "gold_has_end": any(n["role"] == "conclusion" for n in gold_nodes),
        "pred_has_end": any(n["role"] == "conclusion" for n in pred_nodes),
        "gold_has_counter": any(n["role"] == "counter" for n in gold_nodes),
        "pred_has_counter": any(n["role"] == "counter" for n in pred_nodes),
    }


def summarize(rows, certain_only=None):
    ok = [r for r in rows if r["score"]]
    f = lambda a, b: (a / b if b else float("nan"))
    nh = sum(r["score"]["node_hit"] for r in ok); gn = sum(r["score"]["g_nodes"] for r in ok); pn = sum(r["score"]["p_nodes"] for r in ok)
    eh = sum(r["score"]["edge_hit"] for r in ok); ge = sum(r["score"]["g_edges"] for r in ok); pe = sum(r["score"]["p_edges"] for r in ok)
    made_end = sum(1 for r in ok if r["score"]["pred_has_end"] and not r["score"]["gold_has_end"])
    no_end = sum(1 for r in ok if not r["score"]["gold_has_end"])
    made_ctr = sum(1 for r in ok if r["score"]["pred_has_counter"] and not r["score"]["gold_has_counter"])
    no_ctr = sum(1 for r in ok if not r["score"]["gold_has_counter"])
    return {
        "편수": len(rows), "생성 성공": len(ok), "생성 성공률": f(len(ok), len(rows)),
        "평균 시도": f(sum(r["tries"] for r in ok), len(ok)),
        "노드 재현율": f(nh, gn), "노드 정밀도": f(nh, pn),
        "간선 재현율": f(eh, ge), "간선 정밀도": f(eh, pe),
        "구조 완전일치": f(sum(r["score"]["exact"] for r in ok), len(ok)),
        "없는 결론 지어냄": f"{made_end}/{no_end}", "없는 반론 지어냄": f"{made_ctr}/{no_ctr}",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ids"); ap.add_argument("--max-tries", type=int, default=3)
    ap.add_argument("--out", default="results_v0.json"); ap.add_argument("--rescore", action="store_true")
    ap.add_argument("--style", default="direct", choices=["direct", "summary"])
    ap.add_argument("--set", default="test", choices=["test", "dev"], help="test=평가용 30편, dev=개발용 20편")
    a = ap.parse_args()
    tfile, gfile = ("testset_v0.json", "gold_v0.json") if a.set == "test" else ("devset_v0.json", "gold_dev_v0.json")
    ts = json.load(open(HERE / tfile, encoding="utf-8"))
    gold = {g["id"]: g for g in json.load(open(HERE / gfile, encoding="utf-8"))["items"]}
    out = HERE / a.out
    prev = {r["id"]: r for r in json.load(open(out, encoding="utf-8"))["rows"]} if out.exists() else {}
    items = [it for it in ts["items"] if not a.ids or it["id"] in a.ids.split(",")]

    if not a.rescore:
        ns = load_nb_namespace()
        llm = ns["ollama_llm"]()
        for it in items:
            sents = [(s["i"], s["text"]) for s in it["input"]["문장"]]
            last = {}
            def cap(prompt, **kw):
                last["raw"] = llm(prompt, **kw)
                return last["raw"]
            t0 = time.time()
            row = {"id": it["id"], "tries": None, "error": None, "pred_nodes": None, "notes": [], "sec": None}
            try:
                key, meta = ns["make_answer_key"](cap, it["input"]["논제"], sents, max_tries=a.max_tries, style=a.style)
                data = ns["parse_json"](last["raw"])
                row.update(tries=meta["tries"], notes=meta["notes"],
                           pred_nodes=[{"id": n["id"], "role": n["role"], "sentences": meta["sources"][n["id"]],
                                        "target": n.get("target")} for n in data["nodes"] if n["id"] in meta["sources"]])
            except Exception as e:
                row["error"] = f"{type(e).__name__}: {getattr(e, 'problems', e)}"
            row["sec"] = round(time.time() - t0, 1)
            prev[it["id"]] = row
            print(it["id"], "OK" if row["pred_nodes"] else "FAIL", f"tries={row['tries']}", f"{row['sec']}s", row["error"] or "", flush=True)
            json.dump({"rows": list(prev.values())}, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)

    rows = []
    for it in ts["items"]:
        r = prev.get(it["id"])
        if not r:
            continue
        r = dict(r)
        r["score"] = score_item(gold[it["id"]]["nodes"], r["pred_nodes"]) if r["pred_nodes"] else None
        rows.append(r)
    print("\n== 전체 =="); [print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}") for k, v in summarize(rows).items()]
    excl = {"T13", "T14", "T23"} if a.set == "test" else set()
    print("\n== 기사 붙여넣기 글(T13·T14·T23) 제외 ==")
    [print(f"  {k}: {v:.3f}" if isinstance(v, float) else f"  {k}: {v}") for k, v in summarize([r for r in rows if r["id"] not in excl]).items()]
    print("\n== 편별 (노드 일치/정답 노드/모델 노드, 간선 일치/정답 간선) ==")
    for r in rows:
        s = r["score"]
        print(r["id"], "실패" if not s else f"노드 {s['node_hit']}/{s['g_nodes']}/{s['p_nodes']}  간선 {s['edge_hit']}/{s['g_edges']}  {'완전일치' if s['exact'] else ''}")


if __name__ == "__main__":
    main()
