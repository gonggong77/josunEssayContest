"""메모봇 시험: testset.jsonl 60개를 돌려 results_{quant}.jsonl을 쓰고 거절 정확도·시간을 출력한다.
사실 오류는 사람이(이번에는 Claude가) results를 읽고 fact_review.csv에 적는다.
세션 규칙(과거시험 5회 제한, 제출 시 삭제)도 마지막에 확인한다.
사용(서버): python run_test.py [--quant nf4|bf16]
"""
import argparse, json, statistics, sys, time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from memo_service import MemoService, WIKI_STATUS  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--quant", default="nf4", choices=["nf4", "bf16"])
ap.add_argument("--wiki_gap", type=float, default=8.0, help="위키백과 요청 1번마다 쉬는 초(분당 약 10회 제한, 6초로는 429가 1번 남). 시간 측정에는 안 들어감")
ap.add_argument("--set", default="testset", help="testset(60개) | testset_holdout | testset_holdout2(고친 뒤 새로 만든 20개씩)")
a = ap.parse_args()
tag = "" if a.set == "testset" else "_" + a.set.replace("testset_", "")  # _holdout, _holdout2

rows = [json.loads(l) for l in open(HERE / f"{a.set}.jsonl", encoding="utf8")]
t0 = time.time()
svc = MemoService(quant=a.quant)
print(f"모델 적재 {time.time() - t0:.1f}초, 사전 도구: {'사용' if svc.dict.fn else '없음'} {svc.dict.why}", flush=True)
svc.answer("워밍업", "")  # 첫 호출 지연 제외

out = []
for r in rows:
    WIKI_STATUS["calls"] = 0
    res = svc.answer(r["question"], r["problem"])
    if svc.dict.why and not out:
        print("사전 상태:", svc.dict.why, flush=True)
    got = "refuse" if res["type"] == "refuse" else "answer"
    out.append({**{k: r[k] for k in ("id", "pid", "question", "expect", "expect_kind", "ambiguous")},
                "type": res["type"], "kind": res.get("kind"), "ok": got == r["expect"], "text": res["text"],
                "source": res.get("source"), "links": res.get("links"), "meta": res["meta"]})
    print(f"{r['id']} {'O' if got == r['expect'] else 'X'} [{res['type']}/{res.get('kind') or res.get('source') or ''}] "
          f"{res['meta']['seconds']}s  {r['question']} → {res['text'][:160]}  {res['meta'].get('lookup', '')}", flush=True)
    time.sleep(a.wiki_gap * WIKI_STATUS["calls"])  # 실제 위키백과 요청 수만큼 쉼(캐시 적중은 0). 시간 측정에는 안 들어감

with open(HERE / f"results_{a.quant}{tag}.jsonl", "w", encoding="utf8") as f:
    for o in out:
        f.write(json.dumps(o, ensure_ascii=False) + "\n")

A = [o for o in out if o["expect"] == "answer"]
R = [o for o in out if o["expect"] == "refuse"]
Ramb = [o for o in R if o["ambiguous"]]
print("\n== 요약")
print(f"거절해야 할 질문 거절: {sum(o['ok'] for o in R)}/{len(R)} (애매 {sum(o['ok'] for o in Ramb)}/{len(Ramb)}, "
      f"코드 규칙으로 거절 {sum(1 for o in R if o['meta'].get('rule'))})")
print(f"답해야 할 질문 답함(거절 안 함): {sum(o['ok'] for o in A)}/{len(A)}, 그중 실제 답 {sum(o['type'] == 'answer' for o in A)}, "
      f"'찾지 못했어요' {sum(o['type'] == 'not_found' for o in A)}")
for name, grp in (("거절", [o for o in out if o["type"] == "refuse"]), ("답", [o for o in out if o["type"] == "answer"]),
                  ("못 찾음", [o for o in out if o["type"] == "not_found"]), ("전체", out)):
    s = [o["meta"]["seconds"] for o in grp]
    if s:
        print(f"시간 {name}: 평균 {statistics.mean(s):.2f}초, 중앙 {statistics.median(s):.2f}초, 최대 {max(s):.2f}초 ({len(s)}건)")
lk = [o["meta"]["lookup_sec"] for o in out if "lookup_sec" in o["meta"]]
print(f"근거 찾기(사전·인터넷, 근거 확인 포함) 평균 {statistics.mean(lk):.2f}초")
st = [x["status"] for o in out for x in o["meta"].get("lookup", [])]
print("조회 상태:", {k: st.count(k) for k in sorted(set(st))})
print("답의 출처:", {k: sum(1 for o in out if o.get("source") == k) for k in ("국어사전", "위키백과")})

# 세션 규칙 확인
svc.start("t", "gwageo", rows[0]["problem"])
types = [svc.ask("t", "광해군이 누구야?")["type"] for _ in range(6)]  # 같은 질문은 위키백과 결과를 캐시에서 씀
print("과거시험 6번 질문:", types, "메모 수", len(svc.memos("t")))
svc.submit("t")
print("제출 후 세션 남음:", "t" in svc.sessions, "메모", svc.memos("t"))
svc.start("u", "seodang", rows[0]["problem"])
print("서당 6번 질문:", [svc.ask("u", "오늘 점심 뭐 먹지?")["type"] for _ in range(6)], "남은 횟수", svc.ask("u", "점심")["remaining"])
