"""eval_{tag}.jsonl 여러 개를 나란히 놓고 비교표(markdown)를 만든다.

사용: python ft/compare_eval.py runs/ax_qg_v1 bf16 nf4 adapter_nf4  → runs/ax_qg_v1/eval_compare.md
"""
import json, sys
from pathlib import Path

run, tags = Path(sys.argv[1]), sys.argv[2:]
data = {t: [json.loads(l) for l in open(run / f"eval_{t}.jsonl", encoding="utf-8")] for t in tags}
summ = {t: json.loads((run / f"eval_{t}_summary.json").read_text(encoding="utf-8")) for t in tags}
L = ["# 시험 결과 비교", "", "| 모델 | 최대 GPU(GiB) | 1세트 평균(전체 30) | 1세트 평균(기사 10) | 2개 생성 | 코드 검사 탈락 | 학습 논제 그대로 복사 |",
     "|---|---|---|---|---|---|---|"]
for t in tags:
    s = summ[t]
    L.append(f"| {t} | {s['peak_gpu_gib']} | {s['sec_per_set_all']}초 | {s['sec_per_set_article10']}초 | {s['two_questions']}/30 | "
             f"{s['check_fail']} | {s['copied_from_train']} |")
L.append("")
base = data[tags[0]]
for i, x in enumerate(base):
    head = x["keyword"] or x["title"]
    L.append(f"### {x['id']} [{x['category']}] {head}")
    if x["url"]:
        L.append(f"출처: {x['url']}")
    for t in tags:
        y = data[t][i]
        same = "" if t == tags[0] else (" (=" + tags[0] + "와 같음)" if y["questions"] == x["questions"] else "")
        L.append(f"- **{t}** {y['seconds']}초{same}")
        if t == tags[0] or y["questions"] != x["questions"]:
            for j, q in enumerate(y["questions"]):
                note = []
                if y["check"][j]:
                    note.append(f"코드 검사: {y['check'][j]}")
                if y["similar_train"][j]:
                    note.append(f"학습 데이터와 비슷: {y['similar_train'][j]}")
                L.append(f"  {j + 1}. {q}" + (f"  _({'; '.join(note)})_" if note else ""))
    L.append("")
(run / "eval_compare.md").write_text("\n".join(L), encoding="utf-8")
print("\n".join(L))
