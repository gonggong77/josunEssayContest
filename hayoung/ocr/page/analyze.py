"""results/*.jsonl을 다시 읽어 표 하나로 정리 (bench.py 출력에서 지표 재계산, 모델 재실행 없음).

- cer_nows: 공백·줄바꿈 모두 지운 CER (글자 인식)
- cer_sp: 공백·줄바꿈을 모두 공백 1칸으로 맞춘 CER (띄어쓰기 포함, 줄바꿈 위치 무시)
- 일부러 틀린 곳(T3·T5): 그대로 옮김 / 몰래 고침 / 기타
- T3에서 VLM 6개 설정이 모두 똑같이 틀린 곳 → 정답 베껴 쓰기 차이일 수 있음

python analyze.py [--md out.md]
"""
import argparse, json, re
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
SETS = ["t1", "t2", "t3w", "t4", "t3", "t5"]
NAMES = {"t1": "T1 손글씨 줄", "t2": "T2 손글씨 쪽(합성)", "t3w": "T3' 원고지 실제", "t4": "T4 인쇄 논제",
         "t3": "T3 빈 종이 실제", "t5": "T5 인쇄+틀린 맞춤법"}
CONFIGS = [("easyocr", "bf16"), ("varco", "bf16"), ("varco", "nf4"), ("axvl", "bf16"), ("axvl", "nf4"), ("qwen3vl8", "bf16"), ("qwen3vl8", "nf4")]
VLM = [c for c in CONFIGS if c[0] in ("axvl", "qwen3vl8")]  # 12.09 사용자: VARCO 제외

nows = lambda s: re.sub(r"\s", "", s)
sp = lambda s: re.sub(r"\s+", " ", s).strip()


def align(a, b):
    """a(정답)→b 편집 경로. 정답 글자마다 맞았는지(True/False) 목록을 돌려줌. 삽입은 바로 앞 정답 글자의 오류로 침."""
    n, m = len(a), len(b)
    D = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n + 1): D[i][0] = i
    for j in range(m + 1): D[0][j] = j
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i][j] = min(D[i - 1][j] + 1, D[i][j - 1] + 1, D[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
    ok = [True] * n
    i, j = n, m
    while i > 0 or j > 0:
        if i > 0 and j > 0 and D[i][j] == D[i - 1][j - 1] + (a[i - 1] != b[j - 1]):
            if a[i - 1] != b[j - 1]: ok[i - 1] = False
            i, j = i - 1, j - 1
        elif i > 0 and D[i][j] == D[i - 1][j] + 1:
            ok[i - 1] = False; i -= 1
        else:
            if i > 0: ok[i - 1] = False
            j -= 1
    return ok, D[n][m]


def load(model, quant):
    rows = {}
    for tag in ["", "_t5", "_t3"]:
        f = ROOT / "results" / f"{model}_{quant}{tag}.jsonl"
        if f.exists():
            for l in open(f, encoding="utf-8"):
                r = json.loads(l); rows[(r["set"], r["id"])] = r
    summ = ROOT / "results" / f"{model}_{quant}.summary.json"
    return rows, (json.loads(summ.read_text(encoding="utf-8")) if summ.exists() else {})


def typo_count(rows, set_name, typos):
    c = defaultdict(int)
    for (s, i), r in rows.items():
        if s != set_name: continue
        h_n, h_s = nows(r["hyp"]), sp(r["hyp"])
        for t in typos[i]:
            h = h_s if t.get("mode") == "space" else h_n
            c["preserved" if t["wrong"] in h else "corrected" if t["right"] in h else "other"] += 1
    return c


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--md", default=str(ROOT / "results" / "report.md")); a = ap.parse_args()
    typos = {s: {json.loads(l)["id"]: json.loads(l)["typos"] for l in open(DATA / f"{s}.jsonl", encoding="utf-8")} for s in ["t3", "t5"] if (DATA / f"{s}.jsonl").exists()}
    L = []
    L.append("| 모델 | 양자화 | " + " | ".join(NAMES[s] for s in SETS) + " | 쪽당 초(T2) | GPU 최대 GiB | 틀린 곳 그대로 / 몰래 고침 (T3) | (T5) |")
    L.append("|" + "---|" * (len(SETS) + 6))
    data = {}
    for model, quant in CONFIGS:
        rows, summ = load(model, quant)
        data[(model, quant)] = rows
        if not rows: continue
        cells = []
        for s in SETS:
            rs = [r for (ss, _), r in rows.items() if ss == s]
            if not rs: cells.append("—"); continue
            en = sum(align(nows(r["ref"]), nows(r["hyp"]))[1] for r in rs) / max(1, sum(len(nows(r["ref"])) for r in rs))
            es = sum(align(sp(r["ref"]), sp(r["hyp"]))[1] for r in rs) / max(1, sum(len(sp(r["ref"])) for r in rs))
            cells.append(f"{en:.1%} / {es:.1%}")
        t2 = [r["sec"] for (ss, _), r in rows.items() if ss == "t2"]
        tc = []
        for s in ["t3", "t5"]:
            c = typo_count(rows, s, typos.get(s, {})) if s in typos else {}
            n = sum(c.values())
            tc.append(f"{c['preserved']}/{n} · {c['corrected']}/{n}" if n else "—")
        sec = f"{sum(t2)/len(t2):.1f}" if t2 else "—"
        L.append(f"| {model} | {quant} | " + " | ".join(cells) + f" | {sec} | {summ.get('peak_gib', '—')} | {tc[0]} | {tc[1]} |")
    L.append("\n칸 값: CER 공백 제외 / 띄어쓰기 포함(줄바꿈 무시). 전체 글자 기준(micro). 반복 폭주 한 건이 값을 크게 끌어올릴 수 있어 아래 표도 볼 것.")

    # 항목별 CER 중앙값과 폭주 건수(출력이 정답보다 30% 넘게 길거나 토큰 한도에 닿음)
    L.append("\n## 항목별 CER(공백 제외) 중앙값 · 폭주 건수")
    L.append("| 모델 | 양자화 | " + " | ".join(NAMES[s] for s in SETS) + " |")
    L.append("|" + "---|" * (len(SETS) + 2))
    for (model, quant), rows in data.items():
        if not rows: continue
        cells = []
        for s in SETS:
            rs = [r for (ss, _), r in rows.items() if ss == s]
            if not rs: cells.append("—"); continue
            v = sorted(align(nows(r["ref"]), nows(r["hyp"]))[1] / max(1, len(nows(r["ref"]))) for r in rs)
            med = v[len(v) // 2] if len(v) % 2 else (v[len(v) // 2 - 1] + v[len(v) // 2]) / 2
            lim = (256 if s == "t1" else 2048) * (4 if model == "varco" else 1)
            run = sum(len(nows(r["hyp"])) > 1.3 * len(nows(r["ref"])) or r["out_tokens"] >= lim for r in rs)
            cells.append(f"{med:.1%} · {run}/{len(rs)}")
        L.append(f"| {model} | {quant} | " + " | ".join(cells) + " |")

    # T3: A.X·Qwen 4개 설정 모두 틀린 정답 글자 구간
    if "t3" in typos:
        L.append("\n## T3에서 A.X·Qwen 4개 설정(bf16·nf4)이 모두 틀린 곳 (정답 베껴 쓰기 차이일 수 있음)")
        for i in sorted(typos["t3"]):
            ref = None; bad = None
            for cfg in VLM:
                r = data.get(cfg, {}).get(("t3", i))
                if not r: bad = None; break
                ref = nows(r["ref"]); ok, _ = align(ref, nows(r["hyp"]))
                bad = [not o for o in ok] if bad is None else [x and not o for x, o in zip(bad, ok)]
            if not bad: continue
            spans, k = [], 0
            while k < len(bad):
                if bad[k]:
                    e = k
                    while e + 1 < len(bad) and bad[e + 1]: e += 1
                    spans.append(f"정답 `{ref[max(0, k - 3):k]}[{ref[k:e + 1]}]{ref[e + 1:e + 4]}`")
                    k = e + 1
                else: k += 1
            L.append(f"- {i}: " + (", ".join(spans) if spans else "없음"))
    out = "\n".join(L)
    Path(a.md).write_text(out, encoding="utf-8")
    print(out)


if __name__ == "__main__":
    main()
