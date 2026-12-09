"""파인튜닝 전/후 비교표: eval_gen.py 결과 3개 → runs/ax_qg_v1/eval_before_after.md, eval_before_after_summary.json

    전      = 원본 A.X 4.0 Light NF4, 어댑터 없음, 같은 입력 템플릿(qg_format), 생성 상한 120토큰(후와 같음)
    전(긴)  = 전과 같고 생성 상한만 1024토큰 — 원본이 형식을 안 지키고 길게 써서 120에서 잘리므로,
              "논제 1:", "논제 2:" 제목을 끝까지 보고 논제 자체에 같은 기준을 적용하려고 따로 돌림
    후      = 원본 NF4 + runs/ax_qg_v1/adapter (step 60)

사용(서버 166, question_gen/ 에서):
    python ft/compare_before_after.py runs/ax_qg_v1 --before base_nf4 --before-long base_nf4_long --after adapter_nf4_rerun
"""
import argparse, json, re, sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
import topic_filters as tf  # noqa: E402

NUM = re.compile(r"^\s*\d+\s*[.)]\s*\S")
HEAD = re.compile(r"(?m)^[#*\s]*논제\s*(\d)\s*[:：.]?\s*(.+?)\s*$")


def not_analytic(q):
    """score.py(1장 기준선)의 '분석형 질문 아님' 자동 추정과 같은 규칙."""
    bad = re.search(r"(영향|의미|시사점|변화|원인|이유|가능성)(은|는|을|를|이)?\s*(무엇|어떤|어떻게|\?)", q) \
        and not re.search(r"(긍정적|부정적|해야|필요한가|옳은가)", q)
    return not bad


def service_format(raw):
    """답 전체가 '1. …\\n2. …' 두 줄뿐인가(서비스가 기대하는 형식)."""
    lines = [l for l in raw.splitlines() if l.strip()]
    return len(lines) == 2 and all(NUM.match(l) for l in lines)


def headings(raw):
    """원본 모델 출력의 '논제 1: …', '논제 2: …' 제목(마크다운 기호·따옴표 제거)."""
    out = {}
    for n, t in HEAD.findall(raw):
        t = t.strip().strip("*").strip().strip('"“”').strip()
        if n in ("1", "2") and n not in out and t:
            out[n] = t
    return [out[k] for k in sorted(out)]


def load(run, tag):
    rows = [json.loads(l) for l in open(run / f"eval_{tag}.jsonl", encoding="utf-8")]
    summ = json.loads((run / f"eval_{tag}_summary.json").read_text(encoding="utf-8"))
    return rows, summ


def topic_stats(rows, get):
    qs = [q for r in rows for q in get(r)]
    sets2 = sum(len(get(r)) == 2 for r in rows)
    return {"sets_with_2": sets2, "topics": len(qs), "check_fail": sum(bool(tf.check(q)) for q in qs),
            "not_analytic": sum(not_analytic(q) for q in qs)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run", nargs="?", default="runs/ax_qg_v1")
    ap.add_argument("--before", default="base_nf4")
    ap.add_argument("--before-long", default="base_nf4_long")
    ap.add_argument("--after", default="adapter_nf4_rerun")
    ap.add_argument("--pairs", default="G12,G18,A06", help="나란히 보여 줄 세트 id 3개")
    a = ap.parse_args()
    run = Path(a.run)
    (b, bs), (bl, bls), (f, fs) = load(run, a.before), load(run, a.before_long), load(run, a.after)
    n = len(f)

    def basic(rows, s, max_tok):
        return {"format_ok": sum(service_format(r["raw"]) for r in rows),
                "hit_max_tokens": sum(r["new_tokens"] >= max_tok for r in rows),
                "two_questions_parser": s["two_questions"], "check_fail_parser": s["check_fail"],
                "copied_from_train": s["copied_from_train"], "sec_per_set_all": s["sec_per_set_all"],
                "peak_gpu_gib": s["peak_gpu_gib"]}

    summary = {
        "n_sets": n,
        "before": {**basic(b, bs, 120), "tag": a.before},
        "before_long": {**basic(bl, bls, 1024), "tag": a.before_long,
                        "headings": topic_stats(bl, lambda r: headings(r["raw"]))},
        "after": {**basic(f, fs, 120), "tag": a.after, "topics": topic_stats(f, lambda r: r["questions"])},
    }
    hb, ha = summary["before_long"]["headings"], summary["after"]["topics"]
    B, L, A = summary["before"], summary["before_long"], summary["after"]

    T = ["# 파인튜닝 전/후 비교 (서버 166, RTX 4090)", "",
         "같은 30세트(`ft/eval_gen.py`: 학습 데이터에 없는 키워드 20 + 학습에 안 쓴 기사 10, 기사는 12-08 뉴스 캐시)를",
         "같은 입력 템플릿(`ft/qg_format.py`)·탐욕 디코딩으로 생성했다. 만든 코드: `ft/compare_before_after.py`.", "",
         f"- **전**: 원본 `skt/A.X-4.0-Light` NF4, 어댑터 없음 (`eval_{a.before}`, 생성 상한 120토큰 = 후와 같음)",
         f"- **전(긴 상한)**: 전과 같고 생성 상한만 1024토큰 (`eval_{a.before_long}`) — 논제 제목을 끝까지 보려고 따로 돌림",
         f"- **후**: 원본 NF4 + `runs/ax_qg_v1/adapter`(step 60) (`eval_{a.after}`, 기존 `eval_adapter_nf4`와 출력 30/30 같음)", "",
         "## 결과", "",
         "| 항목 | 전 | 후 |", "|---|---|---|",
         f"| 서비스 형식(답이 `1. …` `2. …` 두 줄뿐) | {B['format_ok']}/{n} | {A['format_ok']}/{n} |",
         f"| 120토큰 안에 답이 끝남 | {n - B['hit_max_tokens']}/{n} | {n - A['hit_max_tokens']}/{n} |",
         f"| 논제 2개를 낸 세트 | {hb['sets_with_2']}/{n} ※ | {ha['sets_with_2']}/{n} |",
         f"| `topic_filters` 코드 검사 탈락(논제 수 기준) | {hb['check_fail']}/{hb['topics']} ※ | {ha['check_fail']}/{ha['topics']} |",
         f"| 분석형 질문 아님(1장 기준선 `score.py` 규칙) | {hb['not_analytic']}/{hb['topics']} ※ | {ha['not_analytic']}/{ha['topics']} |",
         f"| 학습 데이터 베낌(띄어쓰기 빼고 완전 일치) | {B['copied_from_train']} | {A['copied_from_train']} |",
         f"| 1세트 평균 시간(상한 120토큰) | {B['sec_per_set_all']}초 | {A['sec_per_set_all']}초 |",
         f"| 최대 GPU | {B['peak_gpu_gib']}GiB | {A['peak_gpu_gib']}GiB |", "",
         "※ 전 조건은 형식을 안 지켜서 서비스 파서(`qg_format.parse_answer`)가 논제 대신 번호 붙은 **찬반 근거 줄**을 읽는다"
         f"(그대로 세면 '2개' {B['two_questions_parser']}/{n}, 코드 검사 탈락 {B['check_fail_parser']}). 그래서 ※ 칸은 **전(긴 상한)** 출력에서"
         " `논제 1:`·`논제 2:` 제목을 뽑아 같은 규칙을 적용한 값이다.",
         f"전(긴 상한)에서 1024토큰에 잘린 세트는 {L['hit_max_tokens']}/{n}. 1세트 평균 {L['sec_per_set_all']}초, 최대 GPU {L['peak_gpu_gib']}GiB."
         f" 제목이 `논제 1:`·`논제 2:` 꼴로 둘 다 나온 세트는 {hb['sets_with_2']}/{n}(나머지는 찬반 근거만 쓰거나 제목 꼴이 다름).", "",
         "## 같은 입력, 전/후 논제 나란히", ""]
    byid = lambda rows: {r["id"]: r for r in rows}  # noqa: E731
    BL, F = byid(bl), byid(f)
    for sid in a.pairs.split(","):
        r = F[sid]
        name = r["keyword"] or r["title"]
        T += [f"### {sid} [{r['category']}] {name}", "", "| | 전 (원본, 어댑터 없음) | 후 (어댑터 켬) |", "|---|---|---|"]
        hs = headings(BL[sid]["raw"])
        for i in range(2):
            bq = hs[i] if i < len(hs) else "(없음)"
            T.append(f"| 논제 {i + 1} | {bq} | {r['questions'][i] if i < len(r['questions']) else '(없음)'} |")
        first = " / ".join(l.strip() for l in BL[sid]["raw"].splitlines() if l.strip())[:160]
        T += ["", f"전 조건 원문 앞부분: `{first} …`", ""]
    T += ["## 읽는 법", "",
          "- 파인튜닝으로 바뀐 것은 주로 **형식과 꼴**이다. 원본은 같은 지시에도 인사말 + 논제 제목 + 찬반 근거를 길게 쓰고,"
          " 제목도 \"~의 필요성\", \"~에 긍정적인 영향을 미친다.\" 같은 명사구·평서문이 섞인다. 후 조건은 30세트 모두 논제 두 줄만 내고, 60개 중 59개가 물음표로 끝나는 질문이다(G09 1개는 평서문).",
          "- 코드 검사 탈락은 전·후 모두 전부 `물음표 없음`이다(전 조건은 제목의 명사구·평서문).",
          "- 1세트 시간 차이는 모델이 빨라진 것이 아니라, 전 조건이 상한(120토큰)까지 쓰다 잘려서 생긴 차이다.",
          "- `분석형 질문 아님`은 1장 기준선과 같은 정규식 자동 추정(\"영향·의미·원인…은 무엇/어떤\" 꼴만 잡음)이라,"
          " 이번 30세트에서는 두 조건을 가르지 못했다(둘 다 전부 통과). 사람 판정이 아니다.",
          ""]
    (run / "eval_before_after.md").write_text("\n".join(T), encoding="utf-8")
    (run / "eval_before_after_summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
