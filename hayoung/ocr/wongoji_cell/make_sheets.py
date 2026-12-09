"""라벨 작업용 시트: 찾은 칸을 크게 잘라 줄·칸 번호와 함께 한 장에 붙인다.

사용: python make_sheets.py <사진 폴더> <출력 폴더> [사진 이름 일부 ...]
"""
import sys
from pathlib import Path

import cv2
import numpy as np

from gridfind import find_grid

CELL = 64
PAD = 4


def sheet(path: Path) -> np.ndarray:
    grid, img = find_grid(path)
    ncol = grid.shape[1]
    width = 40 + ncol * (CELL + PAD)
    rows = []
    header = np.full((22, width, 3), 255, np.uint8)
    for c in range(ncol):
        cv2.putText(header, str(c), (40 + c * (CELL + PAD) + 20, 16), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (0, 0, 255), 1)
    rows.append(header)
    for r, row in enumerate(grid.rows):
        line = np.full((CELL + PAD, width, 3), 255, np.uint8)
        cv2.putText(line, str(r), (5, CELL // 2 + 6), cv2.FONT_HERSHEY_SIMPLEX, 0.7, (255, 0, 0), 2)
        for c in range(len(row.xs) - 1):
            x0, x1 = row.xs[c], row.xs[c + 1]
            crop = img[max(0, row.y0):row.y1, max(0, x0):x1]
            if crop.size == 0:
                continue
            crop = cv2.resize(crop, (CELL, CELL), interpolation=cv2.INTER_CUBIC)
            x = 40 + c * (CELL + PAD)
            line[0:CELL, x:x + CELL] = crop
            cv2.putText(line, str(c), (x + 1, 11), cv2.FONT_HERSHEY_SIMPLEX, 0.35, (0, 0, 255), 1)
        rows.append(line)
    return rows


def main():
    src, out = Path(sys.argv[1]), Path(sys.argv[2])
    keys = sys.argv[3:]
    out.mkdir(parents=True, exist_ok=True)
    for p in sorted(src.glob("*.png")):
        if keys and not any(k in p.name for k in keys):
            continue
        rows = sheet(p)
        header, body = rows[0], rows[1:]
        for k in range(0, len(body), 5):
            s = np.vstack([header] + body[k:k + 5])
            name = f"{p.stem[-14:]}_r{k:02d}.png"
            cv2.imencode(".png", s)[1].tofile(str(out / name))
            print(name, s.shape)


if __name__ == "__main__":
    main()
