"""기준선 결과 자동 채점 + 사람 검토용 표 생성.

사용: python score.py results.jsonl  →  report.md, review.csv
자동: 형식, 카테고리, 자동 전환, 도구 호출, 뉴스 출처(지어낸 링크 여부), 중복, 재요청 겹침, 응답 시간
사람: 카테고리 적합, 쉬움 반영, 논제 품질(0~2) — review.csv에 적어 넣는다
"""
import csv, json, re, statistics, sys
from pathlib import Path

CATS = {"자유주제", "사회", "과학", "철학", "예체능"}


def fmt_ok(p):
    if not isinstance(p, dict):
        return False, "JSON 파싱 실패"
    tp = p.get("topics")
    if not isinstance(tp, list) or len(tp) != 2:
        return False, f"topics 개수 {len(tp) if isinstance(tp, list) else '없음'}"
    for x in tp:
        if not isinstance(x, dict) or not isinstance(x.get("question"), str) or not x["question"].strip() or not str(x.get("instruction") or "").strip():
            return False, "question/instruction 누락"
        if x.get("length") != 800:
            return False, f"length={x.get('length')}"
    if p.get("category") not in CATS:
        return False, f"category={p.get('category')}"
    if not isinstance(p.get("news_sources", []), list):
        return False, "news_sources 형식"
    return True, ""


def main(path):
    rows = [json.loads(l) for l in open(path, encoding="utf-8")]
    m = {k: [0, 0] for k in ["format", "category", "switch", "tool_needed", "tool_unneeded",
                             "sources_real", "no_dup", "new_vs_prev", "not_analytic"]}
    secs, fails, review = [], [], []

    def hit(k, ok, why=""):
        m[k][1] += 1
        m[k][0] += int(bool(ok))
        if not ok:
            fails.append((cid, ti + 1, k, why))

    for r in rows:
        cid = r["id"]
        prev_q = set()
        for ti, o in enumerate(r["turns"]):
            e, p = o["expect"], o["parsed"]
            secs.append(o["seconds"])
            ok, why = fmt_ok(p)
            hit("format", ok, why)
            called = len(o["tool_calls"]) > 0
            if e["tool"] is True:
                hit("tool_needed", called, "도구 미호출")
            elif e["tool"] is False:
                hit("tool_unneeded", not called, "불필요한 도구 호출")
            if not isinstance(p, dict):
                prev_q = set()
                continue
            hit("category", p.get("category") == e["category"], f"{p.get('category')} (기대 {e['category']})")
            if e["changed"] or o["category_in"] != "자유주제":
                hit("switch", bool(p.get("category_changed")) == e["changed"],
                    f"category_changed={p.get('category_changed')} (기대 {e['changed']})")
            if called:
                urls = {a["url"] for c in o["tool_calls"] for a in c["result"].get("articles", [])}
                src = p.get("news_sources") or []
                good = bool(src) and all(isinstance(s, dict) and s.get("url") in urls for s in src)
                hit("sources_real", good, "출처 없음" if not src else "도구 결과에 없는 링크")
            qs = [str(x.get("question", "")).strip() for x in p.get("topics") or [] if isinstance(x, dict)]
            hit("no_dup", len(set(qs)) == len(qs), "중복 논제")
            for q in qs:
                bad = re.search(r"(영향|의미|시사점|변화|원인|이유|가능성)(은|는|을|를|이)?\s*(무엇|어떤|어떻게|\?)", q) \
                    and not re.search(r"(긍정적|부정적|해야|필요한가|옳은가)", q)
                hit("not_analytic", not bad, f"분석형 의심: {q}")
            if e["new"]:
                hit("new_vs_prev", not (set(qs) & prev_q), "이전 논제 재사용")
            for q in p.get("topics") or []:
                if isinstance(q, dict):
                    review.append({"case": cid, "turn": ti + 1, "kind": r["kind"], "user": o["user"],
                                   "category": p.get("category"), "easy_expected": e["easy"],
                                   "question": q.get("question"), "instruction": q.get("instruction"),
                                   "fit(0/1)": "", "easy(0/1)": "", "quality(0-2)": ""})
            prev_q = set(qs)

    out = Path(path).with_name("report.md")
    names = {"format": "형식 준수", "category": "카테고리 일치", "switch": "자동 전환 판단",
             "tool_needed": "최신 이슈 → 도구 호출", "tool_unneeded": "불필요한 도구 호출 안 함",
             "sources_real": "뉴스 출처가 실제 도구 결과", "no_dup": "2개 중 중복 없음",
             "new_vs_prev": "재요청 시 새 논제", "not_analytic": "분석형 질문 아님(자동 추정, 논제 단위)"}
    L = [f"# 기준선 결과 ({Path(path).name})", "", "| 항목 | 통과 | 비율 |", "|---|---|---|"]
    for k, (a, b) in m.items():
        L.append(f"| {names[k]} | {a}/{b} | {a / b * 100:.0f}% |" if b else f"| {names[k]} | 0/0 | - |")
    if secs:
        L += ["", f"턴당 응답 시간: 평균 {statistics.mean(secs):.1f}초, 중앙값 {statistics.median(secs):.1f}초, 최대 {max(secs):.1f}초"]
    L += ["", "## 실패 목록", ""] + [f"- {c} 턴{t} [{names[k]}] {w}" for c, t, k, w in fails]
    L += ["", "## 추천 결과", ""]
    for r in rows:
        for ti, o in enumerate(r["turns"]):
            p = o["parsed"] if isinstance(o["parsed"], dict) else {}
            L.append(f"### {r['id']} 턴{ti + 1} ({r['kind']}) [{o['category_in']}] {o['user']}")
            L.append(f"- 도구 호출: {len(o['tool_calls'])}회 / 출력 카테고리: {p.get('category')} / 전환: {p.get('category_changed')}")
            L.append(f"- message: {p.get('message')}")
            for q in p.get("topics") or []:
                if isinstance(q, dict):
                    L.append(f"  1. {q.get('question')} — {q.get('instruction')} ({q.get('length')}자)")
            if not p:
                L.append("```\n" + o["final_raw"][:800] + "\n```")
            L.append("")
    out.write_text("\n".join(L), encoding="utf-8")
    with open(Path(path).with_name("review.csv"), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(review[0].keys()) if review else ["case"])
        w.writeheader()
        w.writerows(review)
    print("\n".join(L[:14]))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "results.jsonl")
