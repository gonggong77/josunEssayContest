"""545 원래 쌍 vs 뒤바뀐 쌍(논제를 다른 주제 글의 논제로)을 champion(vLLM josun-eval)으로 채점한다. 읽기만."""
import json, random, sys, importlib.util
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
SRC = Path("C:/josunContest"); W = Path(__file__).resolve().parent.parent; H = Path(__file__).parent
spec = importlib.util.spec_from_file_location("평가기", W/"서빙/평가기.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
from common import CODES, essay_text
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
th = json.loads((W/"판/champion/cutpoints.json").read_text(encoding="utf-8"))
scorer = m.VLLM점수기("http://127.0.0.1:18002/v1", "josun-eval", th, 20, 96)
rnd = random.Random(20261215)
ids = []
for s, n in (("val", 120), ("test_unseen", 120)):
    pool = sorted(i for i, e in sp.items() if e["split"] == s); rnd.shuffle(pool); ids += pool[:n]
docs = {}
for i in sp:
    pass
rows = []
for i in ids:
    d = json.loads((SRC/sp[i]["path"]).read_text(encoding="utf-8"))
    rows.append({"id": i, "split": sp[i]["split"], "subject": sp[i]["subject"], "topic": d["info"]["essay_prompt"], "text": essay_text(d),
                 "labels": sp[i]["labels"], "raters": sp[i]["raters"]})
for r in rows:   # 다른 주제 글의 논제
    o = rnd.choice([x for x in rows if x["subject"] != r["subject"]])
    r["swap_topic"], r["swap_subject"] = o["topic"], o["subject"]
def run(job):
    r, cond = job
    topic = {"원래": r["topic"], "뒤바뀜": r["swap_topic"], "뒤바뀜_짧은": r["swap_subject"], "원래_짧은": r["subject"]}[cond]
    out = scorer(m.프롬프트(topic, r["text"]))
    return r["id"], cond, out["점수"], out["기댓값"]
jobs = [(r, c) for r in rows for c in ("원래", "뒤바뀜", "원래_짧은", "뒤바뀜_짧은")]
with ThreadPoolExecutor(6) as ex:
    res = list(ex.map(run, jobs))
by = {r["id"]: r for r in rows}
for i, c, s, e in res:
    by[i].setdefault("점수", {})[c] = s; by[i].setdefault("기댓값", {})[c] = e
json.dump(rows, open(H/"swap_rows.json", "w", encoding="utf-8"), ensure_ascii=False)
for c in ("원래", "뒤바뀜", "원래_짧은", "뒤바뀜_짧은"):
    for code in ("con_prompt", "con_clearance"):
        xs = [r["점수"][c].get(code) for r in rows if r["점수"][c].get(code) is not None]
        ev = [r["기댓값"][c].get(code) for r in rows if r["기댓값"][c].get(code) is not None]
        print(c, code, "평균점수", round(sum(xs)/len(xs), 3), "분포", {k: xs.count(k) for k in range(4)}, "기댓값평균", round(sum(ev)/len(ev), 3))
