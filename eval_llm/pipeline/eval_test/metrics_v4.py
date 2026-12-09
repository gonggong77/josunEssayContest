"""지표 계산 (evaluate_v3.py + bias_check.py 와 같은 식을 결과 폴더·표본 목록만 바꿔 쓸 수 있게 묶음).
사용: python -X utf8 eval_test/metrics_v4.py <결과폴더> <표본json> <그룹키> [재현 결과폴더] [--out 파일]
  예) 교사 상한: data_finetune/labels/_teacher_eval data_finetune/labels/teacher_sample.json pilot
      시험:      eval_test/results/v4base_A eval_test/sample_list_v3.json main100 eval_test/results/v4base_B
환경변수 GROUP=1문단|다문단 이면 그 그룹만.
- 정답: 545 교사 3명 점수의 중앙값, 가중치 0 칸은 미평가(evaluate_v3과 같음).
- 합격선: ±1 ≥ 0.80, QWK ≥ 0.40, 판정 실패 ≤ 10%, 재현율 ≥ 80% (시험계획).
- 보정 QWK·스피어만·교사끼리 100점 환산은 bias_check.py 와 같은 식."""
import itertools
import json
import os
import statistics
import sys
from collections import Counter
from itertools import combinations
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAP = {
    "글 구조의 완결성": ("org", 0, "org_essay"),
    "문단 내 구조의 적절성": ("org", 1, "org_paragraph"),
    "구조의 일관성": ("org", 2, "org_coherence"),
    "주제의 명료성": ("cont", 0, "con_clearance"),
    "사고의 창의성": ("cont", 1, "con_novelty"),
    "프롬프트 독해력": ("cont", 2, "con_prompt"),
    "설명의 구체성": ("cont", 3, "con_description"),
    "문법의 정확성": ("exp", 0, "exp_grammar"),
    "단어 사용의 적절성": ("exp", 1, "exp_vocab"),
    "문장 표현의 적절성": ("exp", 2, "exp_style"),
}
WKEY = {"org": "organization_weight", "cont": "content_weight", "exp": "expression_weight"}
DETAIL = {"org": "essay_scoreT_org", "cont": "essay_scoreT_cont", "exp": "essay_scoreT_exp"}
FAIL_PREFIX = ("판정 실패", "요점 목록 실패", "오류")


def teacher(path):
    d = json.loads((ROOT / path).read_text(encoding="utf8"))
    det = d["score"]["essay_scoreT_detail"]
    out = {}
    for name, (grp, k, wname) in MAP.items():
        if not d["rubric"][WKEY[grp]].get(wname):
            continue
        out[name] = [int(r[k]) for r in det[DETAIL[grp]]]
    return out


def qwk(a, b, K=4):
    n = len(a)
    if n == 0:
        return None
    O = [[0] * K for _ in range(K)]
    for x, y in zip(a, b):
        O[x][y] += 1
    ha, hb = [sum(O[i]) for i in range(K)], [sum(O[i][j] for i in range(K)) for j in range(K)]
    num = sum(((i - j) ** 2) * O[i][j] for i in range(K) for j in range(K))
    den = sum(((i - j) ** 2) * ha[i] * hb[j] / n for i in range(K) for j in range(K))
    return None if den == 0 else 1 - num / den


def within1(a, b):
    return sum(abs(x - y) <= 1 for x, y in zip(a, b)) / len(a) if a else None


def rank(x):
    s = sorted(range(len(x)), key=lambda i: x[i])
    r = [0.0] * len(x)
    i = 0
    while i < len(s):
        j = i
        while j + 1 < len(s) and x[s[j + 1]] == x[s[i]]:
            j += 1
        for k in range(i, j + 1):
            r[s[k]] = (i + j) / 2
        i = j + 1
    return r


def spear(a, b):
    ra, rb = rank(a), rank(b)
    ma, mb = statistics.mean(ra), statistics.mean(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = (sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb)) ** 0.5
    return None if den == 0 else num / den


def load(d, ids):
    out = {}
    for eid in ids:
        f = ROOT / d / f"{eid}.json"
        if f.exists():
            out[eid] = json.loads(f.read_text(encoding="utf8"))
    return out


def compute(res_dir, sample_json, key, repro_dir=None, group=None):
    sample = json.loads((ROOT / sample_json).read_text(encoding="utf8"))
    ids = [i for i in sample[key] if not group or sample["group"][i] == group]
    A = load(res_dir, ids)
    B = load(repro_dir, ids) if repro_dir else {}
    T = {eid: teacher(sample["paths"][eid]) for eid in A}
    rep = {}
    for name in MAP:
        pm, tm, tall, fails, evaln = [], [], [], 0, 0
        for eid, r in A.items():
            if name not in T[eid]:
                continue
            it = r["항목"][name]
            if it.get("measured") is False and not str(it.get("사유", "")).startswith(FAIL_PREFIX):
                continue
            evaln += 1
            if it.get("score") is None:
                fails += 1
                continue
            pm.append(int(it["score"]))
            tm.append(int(statistics.median(T[eid][name])))
            tall.append(T[eid][name])
        n = len(pm)
        ta = [t[name] for t in T.values() if name in t]
        pairs_w1 = [abs(x - y) <= 1 for t in ta for x, y in combinations(t, 2)]
        pair_q = [q for i, j in combinations(range(3), 2) if (q := qwk([t[i] for t in ta], [t[j] for t in ta])) is not None]
        mode = Counter(tm).most_common(1)[0][0] if tm else None
        same = tot = 0
        for eid in B:
            if eid in A and name in T[eid]:
                sa, sb = A[eid]["항목"][name].get("score"), B[eid]["항목"][name].get("score")
                if sa is not None and sb is not None:
                    tot += 1
                    same += sa == sb
        r = dict(n=n, 평가대상=evaln, 판정실패율=None if not evaln else round(fails / evaln, 3),
                 pm1=None if not n else round(within1(pm, tm), 3),
                 qwk=None if not n or qwk(pm, tm) is None else round(qwk(pm, tm), 3),
                 교사끼리_pm1=None if not pairs_w1 else round(sum(pairs_w1) / len(pairs_w1), 3),
                 교사끼리_qwk=None if not pair_q else round(sum(pair_q) / len(pair_q), 3),
                 기준선_pm1=None if not n else round(within1([mode] * n, tm), 3),
                 기준선_qwk=None if not n or qwk([mode] * n, tm) is None else round(qwk([mode] * n, tm), 3),
                 교사분포=dict(sorted(Counter(tm).items())), 모델분포=dict(sorted(Counter(pm).items())),
                 평균오차=None if not n else round(sum(p - t for p, t in zip(pm, tm)) / n, 2),
                 재현_n=tot, 재현율=None if not tot else round(same / tot, 3))
        if n < 15:
            v = "표본 부족"
        else:
            lacks = sum([r["pm1"] < 0.80, (r["qwk"] is None or r["qwk"] < 0.40), r["판정실패율"] > 0.10,
                         (r["재현율"] is not None and r["재현율"] < 0.80)])
            v = "합격" if lacks == 0 else "보류" if lacks == 1 else "불합격"
            if r["재현율"] is None:
                v += "(재현율 미측정)"
        r["판정"] = v
        # bias_check 와 같은 계산 (n >= 10)
        if n >= 10:
            bias = sum(p - t for p, t in zip(pm, tm)) / n
            adj = [min(3, max(0, p - round(bias))) for p in pm]
            r["보정QWK"] = None if qwk(adj, tm) is None else round(qwk(adj, tm), 3)
            r["보정pm1"] = round(within1(adj, tm), 3)
            sp = spear(pm, tm)
            r["스피어만"] = None if sp is None else round(sp, 3)
            ss = [s for i, j in combinations(range(3), 2) if (s := spear([t[i] for t in ta], [t[j] for t in ta])) is not None]
            r["교사끼리_스피어만"] = round(statistics.mean(ss), 3) if ss else None
            mq = statistics.mean([qwk(adj, [t[i] for t in tall]) or 0 for i in range(3)])
            tq = statistics.mean([qwk([t[i] for t in tall], [t[j] for t in tall]) or 0 for i, j in combinations(range(3), 2)])
            ms = statistics.mean([spear(adj, [t[i] for t in tall]) or 0 for i in range(3)])
            ts = statistics.mean([spear([t[i] for t in tall], [t[j] for t in tall]) or 0 for i, j in combinations(range(3), 2)])
            r["모델_교사1명QWK"] = round(mq, 3)
            r["교사_교사QWK"] = round(tq, 3)
            r["교사대비점수"] = None if tq <= 0 else round(min(100, max(0, mq) / tq * 100))
            r["교사대비점수_계산값"] = None if tq <= 0 else round(max(0, mq) / tq * 100)
            r["교사대비점수_스피어만"] = None if ts <= 0 else round(min(100, max(0, ms) / ts * 100))
        rep[name] = r
    sc = [r["교사대비점수"] for r in rep.values() if r.get("교사대비점수") is not None]
    ss = [r["교사대비점수_스피어만"] for r in rep.values() if r.get("교사대비점수_스피어만") is not None]
    secs = [r.get("총초") for r in A.values() if r.get("총초") is not None]
    summary = dict(편수=len(A), 교사대비점수_평균=round(statistics.mean(sc), 1) if sc else None, 항목수=len(sc),
                   스피어만기준_평균=round(statistics.mean(ss), 1) if ss else None,
                   판정=dict(Counter(r["판정"].split("(")[0] for r in rep.values())),
                   글당초_평균=round(statistics.mean(secs), 1) if secs else None,
                   글당초_중앙=round(statistics.median(secs), 1) if secs else None)
    return rep, summary


def table(rep, summary):
    f = lambda x: "-" if x is None else (f"{x:.2f}" if isinstance(x, float) else str(x))
    lines = ["| 항목 | n | ±1 | QWK | 실패 | 재현 | 기준선±1 | 교사끼리QWK | 평균오차 | 보정QWK | 스피어만 | 교사대비 | 판정 |",
             "|---|---|---|---|---|---|---|---|---|---|---|---|---|"]
    for k, r in rep.items():
        lines.append(f"| {k} | {r['n']} | {f(r['pm1'])} | {f(r['qwk'])} | {f(r['판정실패율'])} | {f(r['재현율'])} | {f(r['기준선_pm1'])} | "
                     f"{f(r['교사끼리_qwk'])} | {f(r['평균오차'])} | {f(r.get('보정QWK'))} | {f(r.get('스피어만'))} | {f(r.get('교사대비점수'))} | {r['판정']} |")
    lines.append(f"\n요약: {json.dumps(summary, ensure_ascii=False)}")
    return "\n".join(lines)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    out = sys.argv[sys.argv.index("--out") + 1] if "--out" in sys.argv else None
    if out:
        args = [a for a in args if a != out]
    rep, summary = compute(args[0], args[1], args[2], args[3] if len(args) > 3 else None, os.environ.get("GROUP"))
    print(table(rep, summary))
    if out:
        Path(out).write_text(json.dumps(dict(항목=rep, 요약=summary), ensure_ascii=False, indent=1), encoding="utf8")
