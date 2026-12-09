"""결과 파일 몇 개를 나란히 비교(프롬프트·생성 설정 실험용).

python compare.py results/a.jsonl results/b.jsonl ...
열: 세트별 CER(공백 제외, 전체 글자 기준) · 중앙값 · 폭주 건수, T3·T5 틀린 곳 그대로/고침/기타
"""
import json, re, sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from analyze import align, nows, sp, typo_count, DATA

sys.stdout.reconfigure(encoding="utf-8")
typos = {s: {json.loads(l)["id"]: json.loads(l)["typos"] for l in open(DATA / f"{s}.jsonl", encoding="utf-8")} for s in ["t3", "t5"]}
print("| 실행 | T3 CER (중앙값·폭주) | T5 CER | T3' CER (중앙값·폭주) | T3 틀린 곳 그대로/고침/기타 | T5 그대로/고침/기타 | 쪽당 초 |")
print("|---|---|---|---|---|---|---|")
for f in sys.argv[1:]:
    rows = {}
    for l in open(f, encoding="utf-8"):
        r = json.loads(l); rows[(r["set"], r["id"])] = r
    cells = []
    for s in ["t3", "t5", "t3w"]:
        rs = [r for (ss, _), r in rows.items() if ss == s]
        if not rs: cells.append("—"); continue
        e = [align(nows(r["ref"]), nows(r["hyp"]))[1] for r in rs]
        n = [len(nows(r["ref"])) for r in rs]
        v = sorted(a / b for a, b in zip(e, n))
        run = sum(len(nows(r["hyp"])) > 1.3 * len(nows(r["ref"])) or r["out_tokens"] >= 2048 for r in rs)
        cells.append(f"{sum(e)/sum(n):.1%} ({v[len(v)//2]:.1%}·{run})")
    tc = []
    for s in ["t3", "t5"]:
        c = typo_count(rows, s, typos[s]); tc.append(f"{c['preserved']}/{c['corrected']}/{c['other']}")
    sec = [r["sec"] for r in rows.values()]
    print(f"| {Path(f).stem} | {cells[0]} | {cells[1]} | {cells[2]} | {tc[0]} | {tc[1]} | {sum(sec)/len(sec):.1f} |")
