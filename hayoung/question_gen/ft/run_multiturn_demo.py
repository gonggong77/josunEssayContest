"""멀티턴 기억 시험: 한 학생(student_id)의 대화 4턴을 순서대로 돌린다(모델은 다시 학습하지 않음).

사용(서버): python ft/run_multiturn_demo.py   (실제 정책브리핑 API, 실패하면 news_cache.json)
결과: runs/ax_qg_v1/multiturn_demo.jsonl
"""
import asyncio, json, os, sys, time
from pathlib import Path

os.environ.setdefault("NEWS_OFFLINE", "0")
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import torch  # noqa: E402
from news_client import NewsMCP  # noqa: E402
from qg_service import QGService  # noqa: E402

TURNS = [
    ("사회", "유튜브 관련 논제 추천해줘"),
    ("사회", "다른 거 줘"),
    ("과학", "과학 논제도 받고 싶어요"),
    ("과학", "최신 이슈에 기반한 논제를 추천해줘"),
]


async def main(run="runs/ax_qg_v1"):
    async with NewsMCP() as news:
        t0 = time.time()
        svc = QGService(run, news)
        print(f"모델 적재 {time.time() - t0:.1f}초", flush=True)
        rows = []
        for i, (cat, req) in enumerate(TURNS, 1):
            resp, meta = await svc.recommend(cat, req, student_id="demo-student")
            rows.append({"turn": i, "current": cat, "request": req, "response": resp, "meta": meta})
            print(f"\n== {i}) [{cat}] {req}  ({meta['seconds']}초)")
            print("판단:", meta["judge"], "| 이어받은 키워드:", meta["inherited_keyword"] or "-")
            if meta["news_query"]:
                print("뉴스 검색:", meta["news_query"], "→", len(meta["news_found"]), "건")
            print(json.dumps(resp, ensure_ascii=False, indent=1))
            for t in meta["trace"]:
                drops = [c for c in t["candidates"] if c["drop"]]
                if drops:
                    print("  걸러짐:", t["article"] or "(일반)", drops)
        print("\n최종 상태:", json.dumps(svc.state("demo-student"), ensure_ascii=False))
    out = Path(run) / "multiturn_demo.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"최대 GPU 메모리 {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB → {out}")


if __name__ == "__main__":
    asyncio.run(main())
