"""T3': 원고지 손글씨 실제 사진 12장(검수 라벨 있음) → 줄글 정답.

칸 줄(rows)을 글자로 이어 한 줄씩: □(빈칸)은 공백, 빈 줄은 뺌. '?'(못 읽은 칸)는 정답에서 지움.
python make_t3w.py <labels 폴더> <사진 폴더> <data 폴더>
"""
import json, re, shutil, sys
from pathlib import Path


def row_text(r):
    t = re.sub(r"\{([^}]*)\}", r"\1", r).replace("□", " ").replace("?", "")
    return re.sub(r" +", " ", t).strip()


def main(labels, photos, data):
    labels, photos, data = Path(labels), Path(photos), Path(data)
    (data / "t3w").mkdir(exist_ok=True)
    with open(data / "t3w.jsonl", "w", encoding="utf-8") as f:
        for k, p in enumerate(sorted(labels.glob("*.json"))):
            d = json.loads(p.read_text(encoding="utf-8"))
            lines = [t for t in map(row_text, d["rows"]) if t]
            src = photos / d["image"]
            dst = f"t3w/t3w_{k:02d}{src.suffix}"
            shutil.copy(src, data / dst)
            f.write(json.dumps({"id": f"t3w_{k:02d}", "image": dst, "text": "\n".join(lines), "src": d["image"]}, ensure_ascii=False) + "\n")
    print("T3w", k + 1)


if __name__ == "__main__":
    main(*sys.argv[1:4])
