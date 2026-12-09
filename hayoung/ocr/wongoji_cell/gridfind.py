"""원고지 사진에서 칸(셀) 위치를 찾는다.

흐름
1. 그레이 → 적응 이진화 → 긴 가로선만 남겨 기울기 추정·보정
2. 가로선 y 목록에서 '칸 줄'(간격이 큼)과 '줄 사이 띠'(간격이 작음)를 구분
3. 칸 줄마다 따로 세로선을 찾는다(종이가 휘거나 원근이 있어도 줄 단위로는 거의 곧음)
4. 칸 간격(≈칸 높이)에 맞는 등간격 격자를 고르고, 실제 선이 보이는 범위 안에서만 칸을 만든다
대상: 정면에 가까운 사진. 심하게 기운 사진은 4꼭짓점 원근 보정을 앞에 붙여야 한다(TODO).
"""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path

import cv2
import numpy as np


@dataclass
class Row:
    y0: int
    y1: int
    xs: list[int]                     # 칸 경계 x (칸 수 = len(xs) - 1)


@dataclass
class Grid:
    image: str
    angle: float                      # 보정한 기울기(도)
    size: tuple[int, int]             # 보정된 이미지 (w, h)
    rows: list[Row]
    notes: list[str] = field(default_factory=list)

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.rows), max((len(r.xs) - 1 for r in self.rows), default=0)

    def cells(self):
        """(줄, 칸, x0, y0, x1, y1)"""
        for r, row in enumerate(self.rows):
            for c in range(len(row.xs) - 1):
                yield r, c, row.xs[c], row.y0, row.xs[c + 1], row.y1


def load(path: str | Path) -> np.ndarray:
    data = np.fromfile(str(path), dtype=np.uint8)  # 한글 경로 대응
    img = cv2.imdecode(data, cv2.IMREAD_UNCHANGED)
    if img.ndim == 3 and img.shape[2] == 4:
        alpha = img[:, :, 3:4].astype(np.float32) / 255
        img = (img[:, :, :3] * alpha + 255 * (1 - alpha)).astype(np.uint8)
    elif img.ndim == 2:
        img = cv2.cvtColor(img, cv2.COLOR_GRAY2BGR)
    return img


def binarize(gray: np.ndarray) -> np.ndarray:
    h, w = gray.shape
    return cv2.adaptiveThreshold(gray, 255, cv2.ADAPTIVE_THRESH_MEAN_C, cv2.THRESH_BINARY_INV,
                                 blockSize=max(15, (min(h, w) // 40) | 1), C=7)


def open_lines(binary: np.ndarray, length: int, horizontal: bool) -> np.ndarray:
    k = cv2.getStructuringElement(cv2.MORPH_RECT, (length, 1) if horizontal else (1, length))
    return cv2.morphologyEx(binary, cv2.MORPH_OPEN, k)


def estimate_angle(horiz: np.ndarray) -> float:
    lines = cv2.HoughLinesP(horiz, 1, np.pi / 720, threshold=80,
                            minLineLength=horiz.shape[1] // 6, maxLineGap=10)
    if lines is None:
        return 0.0
    angles, weights = [], []
    for x1, y1, x2, y2 in lines.reshape(-1, 4):
        a = np.degrees(np.arctan2(y2 - y1, x2 - x1))
        if abs(a) < 15:
            angles.append(a)
            weights.append(np.hypot(x2 - x1, y2 - y1))
    if not angles:
        return 0.0
    order = np.argsort(angles)
    cum = np.cumsum(np.array(weights)[order])
    return float(np.array(angles)[order][np.searchsorted(cum, cum[-1] / 2)])  # 가중 중앙값


def rotate(img: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.05:
        return img
    h, w = img.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
    return cv2.warpAffine(img, m, (w, h), flags=cv2.INTER_LINEAR, borderValue=(255, 255, 255))


def peaks(profile: np.ndarray, thr: float, min_gap: int) -> list[tuple[int, float]]:
    """(위치, 세기): 프로필이 thr 이상인 구간마다 하나."""
    idx = np.where(profile >= thr)[0]
    if len(idx) == 0:
        return []
    groups, cur = [], [idx[0]]
    for i in idx[1:]:
        if i - cur[-1] <= 2:
            cur.append(i)
        else:
            groups.append(cur)
            cur = [i]
    groups.append(cur)
    out: list[tuple[int, float]] = []
    for g in groups:
        c = int(round(np.average(g, weights=profile[g])))
        s = float(profile[g].max())
        if out and c - out[-1][0] < min_gap:
            if s > out[-1][1]:
                out[-1] = (c, s)
        else:
            out.append((c, s))
    return out


def split_rows(ys: list[int], height: int = 0) -> tuple[list[tuple[int, int]], list[str]]:
    """가로선 사이 간격을 '칸 높이'와 '줄 사이 띠'로 나눠 칸 줄 후보를 만든다.

    height를 주면, 사진 위·아래 가장자리에서 잘린 칸 줄(70% 이상 보임)도 넣는다.
    """
    if len(ys) < 2:
        return [], ["가로선 부족"]
    gaps = np.diff(ys)
    big = gaps.max()
    cell_h = float(np.median(gaps[gaps > big * 0.6]))
    rows, notes = [], []
    for (a, b), g in zip(zip(ys[:-1], ys[1:]), gaps):
        if cell_h * 0.75 <= g <= cell_h * 1.5:
            rows.append((a, b))
        elif g > cell_h * 1.5:
            notes.append(f"y={a}~{b}: 칸 높이의 {g / cell_h:.1f}배 간격은 건너뜀")
    if height and rows:
        # 첫 칸 줄 위에 줄 사이 띠가 있고, 그 위 칸 줄이 사진 위에서 잘렸으면
        if ys[0] < rows[0][0] and ys[0] < cell_h and ys[0] >= cell_h * 0.7:
            rows.insert(0, (0, ys[0]))
            notes.append("위쪽 잘린 줄 포함")
        if ys[-1] > rows[-1][1] and height - ys[-1] < cell_h and height - ys[-1] >= cell_h * 0.7:
            rows.append((ys[-1], height - 1))
            notes.append("아래쪽 잘린 줄 포함")
    return rows, notes


def lattice(xs: list[tuple[int, float]], pitch_hint: float) -> list[int]:
    """세로선 후보에서 칸 경계를 고른다.

    간격이 칸 크기에 맞는 이웃이 가장 많은 선에서 출발해 왼쪽·오른쪽으로 한 칸씩 걸어가며,
    예상 위치 근처의 후보를 받고(없으면 예상 위치로 채움) 두 칸 연속 후보가 없으면 멈춘다.
    한 칸씩 걸으므로 종이가 휘거나 원근 때문에 간격이 조금씩 변해도 따라간다.
    """
    if len(xs) < 3:
        return []
    pos = np.array([x for x, _ in xs], dtype=float)
    d = np.diff(pos)
    near = d[(d > pitch_hint * 0.6) & (d < pitch_hint * 1.5)]
    if len(near) < 2:
        return []
    pitch = float(np.median(near))
    tol = pitch * 0.2

    def support(x: float) -> int:
        return int(np.sum(np.abs(np.abs(pos - x) - pitch) < tol))

    start = max(pos, key=support)

    def walk(direction: int) -> list[float]:
        out, cur, p, misses = [], start, pitch, 0
        while True:
            expect = cur + direction * p
            cand = pos[np.abs(pos - expect) < tol]
            if len(cand):
                nxt = float(cand[np.argmin(np.abs(cand - expect))])
                p = 0.7 * p + 0.3 * abs(nxt - cur)  # 간격을 조금씩 따라감
                misses = 0
            else:
                nxt = expect
                misses += 1
                if misses >= 2:
                    break
            out.append(nxt)
            cur = nxt
            if len(out) > 200:
                break
        # 끝에 붙은 '후보 없는 채움' 선은 버린다
        while out and not np.any(np.abs(pos - out[-1]) < 1e-6):
            out.pop()
        return out

    left = walk(-1)[::-1]
    right = walk(+1)
    lines = left + [float(start)] + right
    return [int(round(x)) for x in lines] if len(lines) >= 4 else []


def find_grid(path: str | Path, n_cols: int | None = 20) -> tuple[Grid, np.ndarray]:
    img = load(path)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    angle = estimate_angle(open_lines(binarize(gray), max(20, w // 25), True))
    img = rotate(img, angle)
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    binary = binarize(gray)
    horiz = open_lines(binary, max(20, w // 25), True)

    ys = [y for y, _ in peaks(horiz.sum(axis=1).astype(float), horiz.sum(axis=1).max() * 0.25, max(4, h // 150))]
    bands, notes = split_rows(ys, h)
    if not bands:
        return Grid(str(path), round(angle, 2), (w, h), [], notes), img
    cell_h = float(np.median([b - a for a, b in bands]))
    vert = open_lines(binary, max(8, int(cell_h * 0.55)), False)

    rows: list[Row] = []
    cands: list[list[int]] = []
    for a, b in bands:
        m = max(2, int((b - a) * 0.12))
        seg = vert[a + m:b - m]
        prof = seg.sum(axis=0).astype(float) / 255.0 / max(1, seg.shape[0])  # 세로선이 줄 높이를 덮는 비율
        cand = peaks(prof, 0.6, max(4, int(cell_h * 0.3)))
        xs = lattice(cand, cell_h)
        if len(xs) >= 5:
            rows.append(Row(int(a), int(b), xs))
            cands.append([x for x, _ in cand])
        else:
            notes.append(f"y={a}~{b}: 세로선 부족으로 줄 제외")
    if rows:
        notes += complete_from_neighbors(rows, cands, cell_h)
        if n_cols:
            notes += choose_window(rows, horiz, vert, cell_h, n_cols)
        else:
            notes += fit_bounds(rows, horiz, vert, cell_h)
    return Grid(str(path), round(angle, 2), (w, h), rows, notes), img


def complete_from_neighbors(rows: list[Row], cands: list[list[int]], cell_h: float) -> list[str]:
    """세로선이 흐려 칸이 적게 잡힌 줄은 가장 가까운 '칸이 더 많은 줄'의 칸 위치를 빌린다.

    원고지는 위아래 줄의 칸 위치가 거의 같다. 빌린 위치는 이 줄에서 보이는 세로선 근처면 그 선에 맞춘다.
    """
    notes = []
    counts = [len(r.xs) for r in rows]
    for i, row in enumerate(rows):
        donors = sorted((j for j in range(len(rows)) if counts[j] > counts[i]), key=lambda j: abs(j - i))
        if not donors:
            continue
        dxs = rows[donors[0]].xs
        p = (dxs[-1] - dxs[0]) / (len(dxs) - 1)
        offs = [min((x - d for d in dxs), key=abs) for x in row.xs]
        delta = float(np.median(offs))
        if abs(delta) > p * 0.3:
            continue
        own = np.array(cands[i] + row.xs, dtype=float)
        new = []
        for d in dxs:
            e = d + delta
            near = own[np.abs(own - e) < p * 0.2]
            new.append(int(round(near[np.argmin(np.abs(near - e))] if len(near) else e)))
        notes.append(f"y={row.y0}: {len(row.xs) - 1}칸 → 이웃 줄 칸 위치로 {len(new) - 1}칸")
        row.xs = new
    return notes


def _extend(xs: list[int], left: float | None, right: float | None, tol: float) -> list[int]:
    """줄의 등간격 격자를 왼쪽/오른쪽 경계까지 늘리거나 경계 밖은 자른다."""
    p = (xs[-1] - xs[0]) / (len(xs) - 1)
    xs = list(xs)
    if left is not None:
        xs = [x for x in xs if x >= left - tol]
        while xs and xs[0] - p >= left - tol:
            xs.insert(0, int(round(xs[0] - p)))
    if right is not None:
        xs = [x for x in xs if x <= right + tol]
        while xs and xs[-1] + p <= right + tol:
            xs.append(int(round(xs[-1] + p)))
    return xs


def _longest_run(hit: np.ndarray, max_gap: int) -> tuple[int, int] | None:
    idx = np.where(hit)[0]
    if len(idx) == 0:
        return None
    best, cur = (idx[0], idx[0]), [idx[0], idx[0]]
    for i in idx[1:]:
        if i - cur[1] <= max_gap:
            cur[1] = i
        else:
            if cur[1] - cur[0] > best[1] - best[0]:
                best = (cur[0], cur[1])
            cur = [i, i]
    if cur[1] - cur[0] > best[1] - best[0]:
        best = (cur[0], cur[1])
    return int(best[0]), int(best[1])


def fit_bounds(rows: list[Row], horiz: np.ndarray, vert: np.ndarray, cell_h: float) -> list[str]:
    """줄 끝의 칸을 가로선 유무로 늘리거나 자른다.

    원고지 칸은 위·아래에 가로선이 있다. 끝 칸 위아래에 가로선이 거의 없으면 칸이 아니므로 자르고(여백·집게 등),
    격자 바깥 한 칸 자리에 가로선이 이어지면 칸을 늘린다(종이가 휘어 세로선을 못 찾은 곳).
    가운데가 글씨로 가려 끊긴 가로선은 끝 칸 판정에만 쓰므로 영향을 덜 받는다.
    """
    notes = []
    w = horiz.shape[1]
    d = max(2, int(cell_h * 0.15))
    for row in rows:
        p = (row.xs[-1] - row.xs[0]) / (len(row.xs) - 1)
        hit = horiz[max(0, row.y0 - d):row.y0 + d].any(axis=0) | horiz[max(0, row.y1 - d):row.y1 + d].any(axis=0)

        seg = vert[row.y0 + max(2, int((row.y1 - row.y0) * 0.12)):row.y1 - max(2, int((row.y1 - row.y0) * 0.12))]
        vprof = seg.sum(axis=0) / 255.0 / max(1, seg.shape[0])

        def has_vline(x: float) -> bool:
            a, b = int(max(0, x - p * 0.2)), int(min(w, x + p * 0.2))
            return b > a and float(vprof[a:b].max()) >= 0.3

        def cov(a: float, b: float) -> float:
            a, b = int(max(0, a)), int(min(w, b))
            return float(hit[a:b].mean()) if b > a else 0.0

        before = len(row.xs) - 1
        xs = list(row.xs)
        while len(xs) > 3 and cov(xs[0], xs[1]) < 0.4:
            xs.pop(0)
        while len(xs) > 3 and cov(xs[-2], xs[-1]) < 0.4:
            xs.pop()
        while xs[0] - p * 0.9 >= 0 and cov(xs[0] - p, xs[0]) > 0.7 and has_vline(xs[0] - p):
            xs.insert(0, int(round(xs[0] - p)))
        while xs[-1] + p * 0.9 <= w and cov(xs[-1], xs[-1] + p) > 0.7 and has_vline(xs[-1] + p):
            xs.append(int(round(xs[-1] + p)))
        row.xs = xs
        if len(xs) - 1 != before:
            notes.append(f"y={row.y0}: {before}칸 → {len(xs) - 1}칸")
    return notes


def choose_window(rows: list[Row], horiz: np.ndarray, vert: np.ndarray, cell_h: float, n_cols: int) -> list[str]:
    """한 줄 칸 수(n_cols)를 알 때: 격자를 양옆으로 3칸씩 늘린 뒤, 세로선·가로선 증거가 가장 큰 연속 n_cols칸을 고른다."""
    notes = []
    w = horiz.shape[1]
    d = max(2, int(cell_h * 0.15))
    for row in rows:
        xs = row.xs
        p = (xs[-1] - xs[0]) / (len(xs) - 1)
        m = max(2, int((row.y1 - row.y0) * 0.12))
        seg = vert[row.y0 + m:row.y1 - m]
        vprof = seg.sum(axis=0) / 255.0 / max(1, seg.shape[0])
        hit = horiz[max(0, row.y0 - d):row.y0 + d].any(axis=0) | horiz[max(0, row.y1 - d):row.y1 + d].any(axis=0)
        ext = [int(round(xs[0] - k * p)) for k in (3, 2, 1)] + list(xs) + [int(round(xs[-1] + k * p)) for k in (1, 2, 3)]
        ext = [x for x in ext if -p * 0.25 <= x <= w - 1 + p * 0.25]

        def vline(x: int) -> float:
            a, b = int(max(0, x - p * 0.15)), int(min(w, x + p * 0.15 + 1))
            return float(vprof[a:b].max()) if b > a else 0.0

        def hcov(a: int, b: int) -> float:
            a, b = int(max(0, a)), int(min(w, b))
            return float(hit[a:b].mean()) if b > a else 0.0

        if len(ext) - 1 < n_cols:
            continue  # 사진에 n_cols칸이 다 보이지 않음: 그대로 둔다
        best, best_i = -1.0, 0
        for i in range(len(ext) - n_cols):
            win = ext[i:i + n_cols + 1]
            score = sum(min(1.0, vline(x)) for x in win) + sum(hcov(a, b) for a, b in zip(win[:-1], win[1:]))
            if score > best + 1e-9:
                best, best_i = score, i
        new = [max(0, min(w - 1, x)) for x in ext[best_i:best_i + n_cols + 1]]
        if new != xs:
            notes.append(f"y={row.y0}: {len(xs) - 1}칸 → {n_cols}칸 창 선택")
        row.xs = new
    return notes


def draw(grid: Grid, img: np.ndarray) -> np.ndarray:
    out = img.copy()
    for r, c, x0, y0, x1, y1 in grid.cells():
        cv2.rectangle(out, (x0 + 2, y0 + 2), (x1 - 2, y1 - 2), (0, 200, 0), 2)
    for r, row in enumerate(grid.rows):
        cv2.putText(out, str(r), (2, (row.y0 + row.y1) // 2), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 0, 0), 2)
    return out


def main():
    src, outdir = Path(sys.argv[1]), Path(sys.argv[2])
    outdir.mkdir(parents=True, exist_ok=True)
    summary = []
    for p in sorted(src.glob("*.png")) + sorted(src.glob("*.jpg")):
        grid, img = find_grid(p)
        cv2.imencode(".jpg", draw(grid, img))[1].tofile(str(outdir / (p.stem + "_grid.jpg")))
        d = asdict(grid)
        d["shape"] = grid.shape
        summary.append(d)
        per_row = [len(r.xs) - 1 for r in grid.rows]
        print(f"{p.name:42s} angle={grid.angle:+.2f} rows={len(grid.rows):2d} cols/row={per_row}")
    (outdir / "grids.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
