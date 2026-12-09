"""정답 라벨(labels/*.json) 읽기·검사.

한 줄은 문자열 하나: 한 글자 = 한 칸, □ = 빈칸, {..} = 한 칸에 든 여러 글자(예: {20}, {."}), ? = 못 읽음.
"""
import json
import sys
from pathlib import Path

LABEL_DIR = Path(__file__).parent / "labels"


def parse_row(s: str) -> list[str]:
    cells, i = [], 0
    while i < len(s):
        if s[i] == "{":
            j = s.index("}", i)
            cells.append(s[i + 1:j])
            i = j + 1
        else:
            cells.append("" if s[i] == "□" else s[i])
            i += 1
    return cells


def load(path: Path) -> dict:
    d = json.loads(path.read_text(encoding="utf-8"))
    d["cells"] = [parse_row(r) for r in d["rows"]]
    return d


def validate(path: Path) -> list[str]:
    d = load(path)
    errs = [f"{i}행: {len(c)}칸" for i, c in enumerate(d["cells"]) if len(c) != d["cols"]]
    for r, c, _ in d.get("uncertain", []):
        if not (0 <= r < len(d["cells"]) and 0 <= c < d["cols"]):
            errs.append(f"uncertain 범위 밖: {r},{c}")
    return errs


if __name__ == "__main__":
    bad = 0
    for p in sorted(LABEL_DIR.glob("*.json")):
        d, errs = load(p), validate(p)
        filled = sum(1 for row in d["cells"] for x in row if x)
        print(f"{p.name:45s} {len(d['cells']):2d}줄 글자칸 {filled:3d} 불확실 {len(d.get('uncertain', [])):2d} {'OK' if not errs else errs}")
        bad += bool(errs)
    sys.exit(1 if bad else 0)
