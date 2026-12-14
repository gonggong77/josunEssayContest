import json, statistics, sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import numpy as np
import judge
def 끝(p): return [x for x in p.split("\n") if x.strip()][-1]
judge.Q = """[학생 글]
{essay}

[논제]
{topic}

위 학생 글이 이 논제에 대한 답으로 쓴 글인가? 글이 논제와 관련 없는 다른 주제를 다루면 '아니오', 논제에 답하는 글이면 '예'라고만 답하라."""
SRC = Path("C:/josunContest")
sys.path.insert(0, str(SRC/"eval_test")); from metrics_v4 import qwk
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent.parent)); from common import essay_text
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
th = json.loads((Path(__file__).resolve().parent.parent / "판/champion/cutpoints.json").read_text(encoding="utf-8"))
rows = []
for s in ("val", "test_seen", "test_unseen", "main100"):
    for l in open(SRC/f"direct545/preds/direct545_soft/{s}.jsonl", encoding="utf-8"):
        p = json.loads(l)
        if p.get("parsed") is None: continue
        e = sp[p["id"]]; d = json.loads((SRC/e["path"]).read_text(encoding="utf-8"))
        rows.append({"id": p["id"], "pred": {c: int(np.searchsorted(th[c], float(np.dot(v, range(4))), side="right")) for c, v in p["probs"].items() if c in th},
                     "labels": e["labels"], "raters": e["raters"], "T": {"긴": d["info"]["essay_prompt"], "끝문단": 끝(d["info"]["essay_prompt"]), "짧은": e["subject"]},
                     "text": essay_text(d)})
jobs = [(i, f) for i in range(len(rows)) for f in ("긴", "끝문단", "짧은")]
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(lambda j: judge.p_yes(rows[j[0]]["T"][j[1]], rows[j[0]]["text"])[0], jobs))
for (i, f), p in zip(jobs, res): rows[i].setdefault("p", {})[f] = p
json.dump([{k: v for k, v in r.items() if k not in ("text", "T")} for r in rows], open("judge_2200.json", "w", encoding="utf-8"), ensure_ascii=False)
