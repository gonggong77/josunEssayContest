"""답한 질문의 사실 오류 검토표(fact_review.csv). 판정은 Claude가 답·근거 원문(wiki_cache.json)·일반 사실을 대조해 적었다.
판정: 정확 / 부정확(틀리진 않지만 질문에 덜 맞거나 범위가 좁음) / 오류(사실과 다름)
원인: 모델(근거에 없는 말을 지어내거나 바꿈) / 근거(근거 글 자체가 단순화·부정확) / 사전 뜻(일반 뜻이라 논제 맥락과 다름)
"""
import csv, json
from pathlib import Path

HERE = Path(__file__).resolve().parent
REVIEW = {  # id: (판정, 원인, 메모) — 적지 않은 것은 정확
    "A18": ("부정확", "사전 뜻", "기초사전의 일반 뜻(꾸짖음). 논제(풍문 탄핵)의 뜻은 '관리의 잘못을 들어 책임을 묻는 일'"),
    "A19": ("부정확", "사전 뜻", "'조선 시대에'로 좁힘. 논제는 진·후한·당의 환관을 다룸"),
    "A25": ("부정확", "모델", "'처음 유행'을 물었는데 2020년 1월 WHO 비상사태 선언으로 답함. 처음 발생은 2019년 12월(근거 첫 문단에 없음)"),
    "FA05": ("오류", "모델", "근거 첫 문단에 십상시의 결말이 없는데 '점차 약화', '영향력은 사라지지 않았다'를 지어냄. 실제로는 189년 원소 등이 환관을 몰살"),
    "FA06": ("오류", "근거", "위키백과 첫 문단의 '1592년 동래성 전투를 시작으로'를 그대로 옮김. 실제 첫 전투는 부산진 전투"),
    "FA07": ("부정확", "모델", "'누가 만들었어?'에 언제 만들었는지만 답함(근거에 편찬자 없음 → 찾지 못했다고 했어야 함)"),
    "HA04": ("오류", "모델", "근거는 '당의 건국에 공로를 세웠다'인데 '당나라를 건국하고'로 바꿈. 건국한 사람은 아버지 고조 이연"),
}
NOTE = {
    "A01": "첫 문장('160년부터 1623년' — 근거는 1608년)을 숫자 검사가 지움. 재시도도 같은 실수",
    "FA02": "'경박하고 자질구레해진 문체'는 논제 제시문의 표현과 같음(사실과는 맞음)",
    "H2A06": "문장이 아니라 사전 뜻풀이 모양('사치: …')으로 답함",
}
rows = []
for f, setname in (("results_nf4.jsonl", "60문항"), ("results_nf4_forms.jsonl", "사실 질문 꼴 15"),
                   ("results_nf4_holdout.jsonl", "새 질문 20"), ("results_nf4_holdout2.jsonl", "새 질문 2차 20")):
    for l in open(HERE / f, encoding="utf8"):
        o = json.loads(l)
        if o["type"] != "answer" or o["expect"] != "answer":
            continue
        v, why, memo = REVIEW.get(o["id"], ("정확", "", ""))
        ev = [e["title"] for e in o["meta"].get("evidence", []) if e.get("relevant")]
        rows.append({"세트": setname, "id": o["id"], "질문": o["question"], "답": o["text"], "출처": o.get("source"),
                     "근거 문서": " / ".join(ev), "판정": v, "원인": why, "메모": memo or NOTE.get(o["id"], "")})
with open(HERE / "fact_review.csv", "w", encoding="utf-8-sig", newline="") as fp:
    w = csv.DictWriter(fp, fieldnames=list(rows[0]))
    w.writeheader()
    w.writerows(rows)
for s in ("60문항", "사실 질문 꼴 15", "새 질문 20", "새 질문 2차 20"):
    g = [r for r in rows if r["세트"] == s]
    print(s, "답", len(g), {k: sum(r["판정"] == k for r in g) for k in ("정확", "부정확", "오류")})
print("전체 답", len(rows), {k: sum(r["판정"] == k for r in rows) for k in ("정확", "부정확", "오류")})
