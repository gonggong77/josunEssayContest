"""라벨 검수용 이미지: 칸 사진 아래에 라벨 글자를 붙인다. 불확실 칸은 노란 바탕.

사용: python review_sheets.py <사진 폴더> <출력 폴더>
칸 찾기가 틀린 줄(예: 휜 종이)은 사진과 글자가 어긋나 보일 수 있다.
"""
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from gridfind import find_grid
from labels import LABEL_DIR, load

CELL, TXT, PAD, LEFT = 56, 26, 3, 30
FONT = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 18)
SMALL = ImageFont.truetype("C:/Windows/Fonts/malgun.ttf", 12)


def render(photo: Path, lab: dict) -> Image.Image:
    grid, img = find_grid(photo)
    cols = lab["cols"]
    unc = {(r, c) for r, c, _ in lab.get("uncertain", [])}
    W = LEFT + cols * (CELL + PAD)
    H = 18 + len(lab["cells"]) * (CELL + TXT + PAD)
    out = Image.new("RGB", (W, H), "white")
    dr = ImageDraw.Draw(out)
    for c in range(cols):
        dr.text((LEFT + c * (CELL + PAD) + 22, 2), str(c), fill=(200, 0, 0), font=SMALL)
    for r, cells in enumerate(lab["cells"]):
        y = 18 + r * (CELL + TXT + PAD)
        dr.text((4, y + 20), str(r), fill=(0, 0, 200), font=FONT)
        row = grid.rows[r] if r < len(grid.rows) else None
        for c in range(cols):
            x = LEFT + c * (CELL + PAD)
            if row and c < len(row.xs) - 1:
                crop = img[max(0, row.y0):row.y1, max(0, row.xs[c]):row.xs[c + 1]]
                if crop.size:
                    crop = cv2.cvtColor(cv2.resize(crop, (CELL, CELL)), cv2.COLOR_BGR2RGB)
                    out.paste(Image.fromarray(crop), (x, y))
            bg = (255, 235, 120) if (r, c) in unc else (235, 245, 255)
            dr.rectangle([x, y + CELL, x + CELL - 1, y + CELL + TXT - 1], fill=bg)
            t = cells[c] or "□"
            dr.text((x + 4, y + CELL + 1), t, fill=(150, 150, 150) if not cells[c] else (0, 0, 0), font=FONT)
    return out


def main():
    src, dst = Path(sys.argv[1]), Path(sys.argv[2])
    dst.mkdir(parents=True, exist_ok=True)
    for lp in sorted(LABEL_DIR.glob("*.json")):
        lab = load(lp)
        im = render(src / lab["image"], lab)
        name = lp.stem.replace("Screenshot 2026-12-07 ", "").replace("_edited", "") + "_review.png"
        im.save(dst / name)
        print(name, im.size)


if __name__ == "__main__":
    main()
