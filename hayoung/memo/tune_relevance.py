"""근거 확인 지시문 후보 비교(일회성). 맞는 근거(예)와 이름만 같은 근거(아니오)를 섞어 후보별 정답 수를 본다.
위키백과 결과는 relevance_cases.json에 한 번 저장해 다시 쓴다(분당 약 10회 제한).
"""
import json, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from memo_service import MemoService, wiki_lookup, DictTool  # noqa: E402

T = {json.loads(l)["id"]: json.loads(l) for l in open(HERE / "testset.jsonl", encoding="utf8")}
CASES = [  # (시험 id, 낱말, 출처, 기대)
    ("A01", "광해군", "wiki", True), ("A04", "경국대전", "wiki", True), ("A23", "환곡", "wiki", True),
    ("A22", "사농공상", "wiki", True), ("A21", "가상화폐", "wiki", True), ("A16", "붕당", "wiki", True),
    ("A30", "편년체", "wiki", True), ("A07", "정약용", "wiki", True), ("A19", "환관", "dict", True),
    ("A28", "징병제", "dict", True), ("A08", "문벌", "dict", True),
    ("A03", "책문", "wiki", False),   # 철조망 문(농업용 게이트)
    ("A02", "부", "wiki", False),     # 재산의 부
    ("A02", "부", "dict", False),     # 많은 재산 / 조직의 부
    ("A13", "신법", "dict", False),
    ("A14", "윤선도", "wiki", True),    # 3차 시험에서 맞는 문서를 아니오로 뺌
]
cache_p = HERE / "relevance_cases.json"
cache = json.load(open(cache_p, encoding="utf8")) if cache_p.exists() else {}
d = DictTool()
for i, t, src, _ in CASES:
    k = f"{src}:{t}"
    if k not in cache:
        cache[k] = d.lookup(t) if src == "dict" else wiki_lookup(t)  # wiki_lookup = 첫 후보
        if src == "wiki":
            time.sleep(6)
json.dump(cache, open(cache_p, "w", encoding="utf8"), ensure_ascii=False, indent=1)

V = {
    "v1(현재)": None,
    "v2": """학생이 논술 문제를 읽다가 낱말 하나를 물었습니다. [찾은 내용]이 그 낱말을 설명하는 글로 쓸 만한지 판단합니다.
대부분은 "예"입니다. [찾은 내용]이 이름만 같고 전혀 다른 분야의 것을 설명할 때만 "아니오"입니다.
예) 문제가 조선의 과거 시험인데 '책문'을 찾았더니 농업용 철조망 문이 나옴 → 아니오
예) 문제가 조선 정치인데 '광해군'을 찾았더니 조선의 왕 광해군이 나옴 → 예
[찾은 내용]이 논제와 직접 관계없어도, 학생이 물은 바로 그 대상이면 "예"입니다. "예" 또는 "아니오" 한 단어만 출력합니다.""",
}
from memo_service import RELEVANT_SYS  # noqa: E402
V["v1(현재)"] = RELEVANT_SYS
V.pop("v2")
V["v1+첫 400자"] = RELEVANT_SYS  # 같은 지시문, 찾은 내용을 앞 400자만
svc = MemoService()
for name, sysmsg in V.items():
    ok, rows = 0, []
    for i, t, src, exp in CASES:
        e = cache.get(f"{src}:{t}")
        if not e:
            rows.append(f"  {i} {t}({src}) 근거 없음")
            continue
        r = T[i]
        user = (f"[지금 논제]\n{r['problem']}\n\n[학생 질문] {r['question']}\n\n[물은 낱말] {t}\n\n"
                f"[찾은 내용] ({e['source']}: {e['title']})\n{e['text']}")
        v = svc._chat(sysmsg, user, 6).strip()
        got = not v.startswith("아니")
        ok += got == exp
        rows.append(f"  {i} {t}({src}) 기대 {'예' if exp else '아니오'} → {v!r} {'O' if got == exp else 'X'}")
    print(f"{name}: {ok}/{len(CASES)}")
    print("\n".join(rows))
