"""서비스 연결 실제 실행: "카테고리+키워드" 요청 3개 + "최신 이슈로 추천해줘" 요청 3개.

사용(서버): python ft/run_service_demo.py [--mode adapter|merged] [--latest]
  기본은 실제 정책브리핑 API(NEWS_OFFLINE=0, 키는 같은 폴더 .env). API가 실패하면 policy_news가 news_cache.json으로 대체.
  키 없이 스냅샷만 쓰려면 NEWS_OFFLINE=1.
결과: runs/ax_qg_v1/service_demo_{mode}.jsonl
"""
import argparse, asyncio, json, os, sys, time
from pathlib import Path

os.environ.setdefault("NEWS_OFFLINE", "0")  # 실제 API(.env 키). 실패하면 news_cache.json으로 대체(policy_news)
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(HERE.parent))
import torch  # noqa: E402
from news_client import NewsMCP  # noqa: E402
from qg_service import QGService  # noqa: E402

REQUESTS = [
    ("사회", "청소년 아르바이트 최저임금에 대한 논제 추천해 줘"),
    ("과학", "유전자 편집 기술로 논제 만들어 줘"),
    ("예체능", "아이돌 연습생 관련 논제 줘"),
    ("사회", "최신 이슈로 추천해줘"),
    ("과학", "최신 이슈로 추천해줘"),
    ("자유주제", "최신 이슈로 추천해줘"),
]
EXTRA = [("과학", "요즘 우주 탐사 뉴스로 논제 추천해 줘")]  # 캐시에 관련 기사가 없을 때(대체 경로) 확인용
LATEST = [(c, "최신 이슈에 기반한 논제를 추천해줘") for c in ("사회", "과학", "자유주제")]  # 실시간 뉴스 확인용


async def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default="runs/ax_qg_v1")
    ap.add_argument("--mode", default="adapter", choices=["adapter", "merged"])
    ap.add_argument("--extra", action="store_true", help="대체 경로 확인 요청만 실행")
    ap.add_argument("--latest", action="store_true", help="실시간 뉴스 확인 요청(사회·과학·자유주제)만 실행")
    a = ap.parse_args()
    torch.cuda.reset_peak_memory_stats()
    async with NewsMCP() as news:
        t0 = time.time()
        svc = QGService(a.run, news, mode=a.mode)
        print(f"모델 적재 {time.time() - t0:.1f}초, GPU {torch.cuda.memory_allocated() / 2**30:.2f} GiB", flush=True)
        rows = []
        for cat, req in (LATEST if a.latest else EXTRA if a.extra else REQUESTS):
            resp, meta = await svc.recommend(cat, req)
            rows.append({"current": cat, "request": req, "response": resp, "meta": meta})
            print(f"\n== [{cat}] {req}  ({meta['seconds']}초)")
            print("판단:", meta["judge"])
            if meta["news_query"]:
                print("뉴스 검색:", meta["news_query"], "→", len(meta["news_found"]), "건")
            print(json.dumps(resp, ensure_ascii=False, indent=1))
            for t in meta["trace"]:
                drops = [c for c in t["candidates"] if c["drop"]]
                if drops:
                    print("  걸러짐:", t["article"] or "(일반)", drops)
    out = Path(a.run) / f"service_demo_{a.mode}{'_latest' if a.latest else '_extra' if a.extra else ''}.jsonl"
    with open(out, "w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    print(f"\n최대 GPU 메모리 {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB → {out}")


if __name__ == "__main__":
    asyncio.run(main())
