"""545 원본(C:/josunContest)에서 편마다 문단 수·문장 수·교사 점수를 모은다(rows.json, git에 넣지 않음). 7분쯤 걸린다."""
import json, sys, statistics
from collections import Counter, defaultdict
from pathlib import Path
SRC = Path("C:/josunContest")
sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "tools"))   # 저장소 tools/
from split_sentences import split_sentences
sp = json.loads((SRC/"direct545/data/split.json").read_text(encoding="utf-8"))["essays"]
rows = []
for eid, e in sp.items():
    d = json.loads((SRC/e["path"]).read_text(encoding="utf-8"))
    paras = [p["paragraph_txt"].replace("#@문장구분#", "") for p in d["paragraph"]]
    paras = [p for p in paras if p.strip()]
    text = "\n".join(paras)
    rows.append({"id": eid, "split": e["split"], "np": len(paras), "ns": len(split_sentences(text)), "labels": e["labels"], "raters": e["raters"]})
json.dump(rows, open(Path(__file__).parent/"rows.json", "w", encoding="utf-8"), ensure_ascii=False)
print(len(rows), Counter(r["np"] for r in rows).most_common(10))
