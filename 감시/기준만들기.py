"""드리프트 기준(주제 22): 평가 모델이 배운 545 학습 글(train)의 숫자 요약 → 감시/기준_545.json

  python 감시/기준만들기.py --샘플 /mnt/c/josunContest/direct545/data/samples/train.jsonl

545는 AI Hub 데이터라 저장소·Git에 옮기지 않는다(평가 파트 결정). 여기서는 원문 없이 특징마다 숫자 2,000개(무작위)만 남긴다.
평균점수 = 교사 점수 7항목 평균(0~3). 앱 쪽은 평가 모델이 낸 11항목 평균이라 완전히 같은 잣대는 아니다(재생 화면에 적어 둠).
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from 특징 import 글특징, 특징열  # noqa: E402

ap = argparse.ArgumentParser()
ap.add_argument("--샘플", default="/mnt/c/josunContest/direct545/data/samples/train.jsonl")
ap.add_argument("--개수", type=int, default=2000)
a = ap.parse_args()
p = Path(a.샘플)
if not p.exists():
    raise SystemExit(f"멈춤: 학습 샘플이 없습니다: {p}  (평가 파트 원본 폴더 C:\\josunContest\\direct545\\data\\samples)")
값 = {k: [] for k in 특징열}
for 줄 in open(p, encoding="utf-8"):
    d = json.loads(줄)
    u = d["messages"][0]["content"]
    논제 = u.split("[논제]", 1)[1].split("[평가 항목]", 1)[0]
    글 = u.split("[학생 글]", 1)[1].split("[답 형식]", 1)[0]
    f = 글특징(글, 논제)
    점수 = [v for v in d["labels"].values() if isinstance(v, (int, float))]
    f["평균점수"] = sum(점수) / len(점수) if 점수 else None
    for k in 특징열:
        if f[k] is not None:
            값[k].append(f[k])
n = len(값["글자수"])
random.seed(20261215)
요약 = {k: sorted(random.sample(v, min(a.개수, len(v)))) for k, v in 값.items()}
sha = hashlib.sha256(p.read_bytes()).hexdigest()[:12]
out = Path(__file__).resolve().parent / "기준_545.json"
out.write_text(json.dumps({"출처": f"direct545 {p.name}", "sha256_12": sha, "글수": n, "값": 요약}, ensure_ascii=False), encoding="utf-8")
print(f"기준을 만들었습니다: {out.name}  (train {n:,}편, 데이터 sha {sha}, 특징마다 {min(a.개수, n):,}개)")
for k, v in 요약.items():
    print(f"  {k:<6} 가운데값 {v[len(v) // 2]:>7.2f}   10%~90% {v[len(v) // 10]:.1f} ~ {v[len(v) * 9 // 10]:.1f}")
