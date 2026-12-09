"""칸 하나 단위 OCR 부품: 빈칸 판별(잉크 비율)과 인식기 입력 만들기, EasyOCR 인식기.

인식기는 `recognize(cell_img) -> (글자, 신뢰도)`만 맞추면 바꿔 끼울 수 있다(나중에 4090 학습 분류기).
"""
import cv2
import numpy as np

MARGIN = 0.14       # 빈칸 판별은 칸 안쪽만 본다(격자선 제외)
CELL = 64
BLANK_THR = 0.01    # 잉크 점수가 이보다 크면 글자 칸
CORNER_W = 0.0      # 구석 점 검사: 규칙으로는 부호/빈칸이 안 갈림(부호 18/21 잡으면 빈칸 95/815 오인) → 꺼 둠, 분류기에 맡김

def ink_mask(crop: np.ndarray, delta: int = 45) -> np.ndarray:
    """어두운(잉크) 픽셀. 빨간 V 표시·빨간/초록 격자선 같은 채도 높은 밝은 색은 뺀다."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    bg = float(np.percentile(gray, 90))
    dark = gray < bg - delta
    h, sat = hsv[..., 0], hsv[..., 1]
    colored = (sat > 90) & (hsv[..., 2] > 90)
    # 빨강·주황 교정 표시(빈칸 V 등): 채도 S 30~80, 색상 빨강. 연필은 S 5~20이라 남는다. 파란 펜도 남는다.
    reddish = (sat > 32) & ((h < 14) | (h > 160))
    colored |= reddish
    return dark & ~colored


def inner(img: np.ndarray, row, c: int) -> np.ndarray:
    x0, x1 = row.xs[c], row.xs[c + 1]
    y0, y1 = row.y0, row.y1
    mx, my = int((x1 - x0) * MARGIN), int((y1 - y0) * MARGIN)
    return img[max(0, y0 + my):y1 - my, max(0, x0 + mx):x1 - mx]


def ink_ratio(crop: np.ndarray) -> float:
    if crop.size == 0:
        return 0.0
    m = ink_mask(crop)
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((2, 2), np.uint8))
    return float(m.mean())


def ocr_input_raw(img: np.ndarray, row, c: int) -> np.ndarray:
    """v1: 칸(격자선 살짝 제외)을 회색 그대로, 양옆 흰 여백."""
    x0, x1 = row.xs[c], row.xs[c + 1]
    mx, my = int((x1 - x0) * 0.07), int((row.y1 - row.y0) * 0.07)
    crop = img[max(0, row.y0 + my):row.y1 - my, max(0, x0 + mx):x1 - mx]
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (CELL, CELL), interpolation=cv2.INTER_CUBIC)
    g = cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
    pad = np.full((CELL, CELL // 2), 255, np.uint8)
    return np.hstack([pad, g, pad])


def ocr_input(img: np.ndarray, row, c: int) -> np.ndarray:
    """v2: 칸을 조금 넓게 잘라 격자선(칸 길이 60% 넘는 가로·세로 획)·색 표시를 지우고,
    남은 잉크만 흰 바탕 가운데에 놓는다."""
    x0, x1 = row.xs[c], row.xs[c + 1]
    w, h = x1 - x0, row.y1 - row.y0
    crop = img[max(0, row.y0 - h // 10):row.y1 + h // 10, max(0, x0 - w // 10):x1 + w // 10]
    crop = cv2.resize(crop, (96, 96), interpolation=cv2.INTER_CUBIC)
    m = ink_mask(crop).astype(np.uint8) * 255
    lines = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, 50), np.uint8)) | \
        cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((50, 1), np.uint8))
    m = cv2.subtract(m, cv2.dilate(lines, np.ones((3, 3), np.uint8)))
    # 테두리 밖(이웃 칸)에서 넘어온 조각 제거: 가운데 칸 영역에 걸친 덩어리만 남긴다
    n, lab, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    keep = np.zeros_like(m)
    lo, hi = 96 * 0.1 / 1.2, 96 * 1.1 / 1.2
    comps = []
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        cx, cy = x + bw / 2, y + bh / 2
        if area >= 6 and lo < cx < hi and lo < cy < hi:
            comps.append((i, area))
    total = sum(a for _, a in comps)
    for i, area in comps:
        if area >= 0.04 * total:          # 작은 잡티는 글자 크기 맞추기를 망치므로 뺀다
            keep[lab == i] = 255
    out = np.full((CELL, CELL), 255, np.uint8)
    ys, xs = np.nonzero(keep)
    if len(xs) == 0:
        return out
    g = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
    g = np.where(keep > 0, g, 255).astype(np.uint8)
    g = cv2.normalize(g, None, 0, 255, cv2.NORM_MINMAX)
    by0, by1, bx0, bx1 = ys.min(), ys.max() + 1, xs.min(), xs.max() + 1
    piece = g[by0:by1, bx0:bx1]
    s = 44 / max(piece.shape)
    piece = cv2.resize(piece, (max(1, int(piece.shape[1] * s)), max(1, int(piece.shape[0] * s))),
                       interpolation=cv2.INTER_AREA)
    ph, pw = piece.shape
    oy, ox = (CELL - ph) // 2, (CELL - pw) // 2
    out[oy:oy + ph, ox:ox + pw] = piece
    return out



def corner_ink(img: np.ndarray, row, c: int) -> float:
    """칸 아래쪽 절반(구석 포함)의 잉크 비율. 마침표·쉼표는 칸 구석에 작게 찍혀 inner()에 안 잡힌다.
    격자선(칸 너비 절반 넘는 가로·세로 획)은 지운다."""
    x0, x1 = row.xs[c], row.xs[c + 1]
    w, h = x1 - x0, row.y1 - row.y0
    crop = img[row.y0 + h // 2:row.y1 - max(1, h // 25), x0 + max(1, w // 25):x1 - max(1, w // 25)]
    if crop.size == 0:
        return 0.0
    crop = cv2.resize(crop, (64, 32), interpolation=cv2.INTER_AREA)
    m = ink_mask(crop, delta=28).astype(np.uint8) * 255   # 연필 점은 옅어서 문턱을 낮춘다
    lines = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((1, 30), np.uint8)) |         cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((18, 1), np.uint8))
    m = cv2.subtract(m, cv2.dilate(lines, np.ones((3, 3), np.uint8)))
    # 점·쉼표 모양(작고 뭉친 덩어리)만 센다. 긴 획(글자 일부·이웃 칸 침범)은 뺀다.
    n, _, st, _ = cv2.connectedComponentsWithStats(m, connectivity=8)
    mass = 0
    for i in range(1, n):
        x, y, bw, bh, area = st[i]
        if area >= 4 and bw <= 16 and bh <= 20 and area >= 0.3 * bw * bh:
            mass += area
    return mass / m.size


def cell_ink(img: np.ndarray, row, c: int) -> float:
    """빈칸 판별 점수: 칸 안쪽 잉크와 아래 구석 잉크 중 큰 값."""
    return max(ink_ratio(inner(img, row, c)), corner_ink(img, row, c) * CORNER_W)


class EasyOCRCell:
    """EasyOCR 인식기를 칸 하나용으로. 허용 글자를 한글·숫자·문장부호로 제한한다
    (제한이 없으면 격자선 흔적을 '~'·'기' 등으로 붙여 읽는다: 23%→51%)."""

    name = "easyocr"

    def __init__(self, gpu: bool = True):
        import easyocr
        self.reader = easyocr.Reader(["ko", "en"], gpu=gpu, verbose=False)
        self.version = easyocr.__version__
        self.allow = "".join(ch for ch in self.reader.character
                             if "가" <= ch <= "힣" or ch.isdigit() or ch in ".,?!'\"")  # 괄호·하이픈은 격자선 흔적으로 오인돼 뺌

    def recognize(self, cell_img: np.ndarray) -> tuple[str, float]:
        res = self.reader.recognize(cell_img, detail=1, allowlist=self.allow)
        if not res:
            return "", 0.0
        return res[0][1].replace(" ", ""), float(res[0][2])

    def read(self, img: np.ndarray, row, c: int) -> tuple[str, float, list[str]]:
        text, conf = self.recognize(ocr_input(img, row, c))
        return text, conf, []


# ---------------------------------------------------------------- 칸 분류기 입력
VIEW = 64          # 분류기 입력 크기
VIEW_M = 0.12      # 칸 둘레로 이만큼(칸 크기 비율) 더 자른다: 칸 구석의 부호·격자선 위치를 그대로 보이게
# → 64px 안에서 칸 경계는 약 6px, 58px 자리. train/synth.py가 같은 기하로 합성한다.


def remove_red(crop: np.ndarray) -> np.ndarray:
    """빨강·주황(빈칸 V 표시, 빨간 격자선)을 종이색으로 지운다."""
    hsv = cv2.cvtColor(crop, cv2.COLOR_BGR2HSV)
    h, s = hsv[..., 0], hsv[..., 1]
    v = hsv[..., 2]
    # 밝은 빨강만(V 표시·빨간 선은 밝기 V 100~160). 어두운 연필 획은 색상이 불안정해 빨강으로 잡힐 수 있어 뺀다.
    # 1px 넓혀 지우면 연필 획 가장자리까지 지워져 글자 정확도가 84%→79%로 떨어졌다(2026-12-07) → 넓히지 않는다.
    red = (s > 32) & ((h < 14) | (h > 160)) & (v > 90)
    out = crop.copy()
    if red.any():
        gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
        rest = ~red & (gray > np.percentile(gray, 40))
        paper = np.median(crop[rest], axis=0) if rest.any() else np.percentile(crop.reshape(-1, 3), 70, axis=0)
        out[red] = paper.astype(np.uint8)
    return out


def cell_view(img: np.ndarray, row, c: int) -> np.ndarray:
    """칸 분류기 입력: 칸 + 둘레 12%를 잘라 빨강 지우고 회색 64×64, 종이 밝기를 255로 맞춘다.
    글자를 가운데로 옮기거나 키우지 않는다(부호는 위치·크기가 단서)."""
    x0, x1 = row.xs[c], row.xs[c + 1]
    w, h = x1 - x0, row.y1 - row.y0
    mx, my = int(round(w * VIEW_M)), int(round(h * VIEW_M))
    H, W = img.shape[:2]
    ya, yb, xa, xb = row.y0 - my, row.y1 + my, x0 - mx, x1 + mx
    crop = img[max(0, ya):min(H, yb), max(0, xa):min(W, xb)]
    crop = cv2.copyMakeBorder(crop, max(0, -ya), max(0, yb - H), max(0, -xa), max(0, xb - W),
                              cv2.BORDER_REPLICATE)
    g = cv2.cvtColor(remove_red(crop), cv2.COLOR_BGR2GRAY)
    g = cv2.resize(g, (VIEW, VIEW), interpolation=cv2.INTER_AREA)
    return normalize_paper(g)


def normalize_paper(g: np.ndarray) -> np.ndarray:
    """종이(밝은 쪽 90%)를 255로 늘린다. 합성 이미지에도 똑같이 적용한다."""
    p = float(np.percentile(g, 90))
    if p < 1:
        return g
    return np.clip(g.astype(np.float32) * (255.0 / p), 0, 255).astype(np.uint8)
