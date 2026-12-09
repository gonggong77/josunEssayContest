"""글자 이미지 → 원고지 칸 사진처럼 보이는 64×64 학습 이미지 합성.

기하는 ocr/cellocr.cell_view와 같다: 64px 안에서 칸 경계가 약 6px·58px(둘레 12%).
실제 칸에서 본 것(2026-12-07 검수 사진 12장):
- 회색 격자선(빨간 선은 전처리에서 지워져 안 보임, 가끔 선 없음)
- 글자 크기·위치 제각각, 칸 밖으로 넘침, 이웃 칸 글자가 가장자리에 들어옴
- 연필은 옅고 펜은 진함, 뒷면 비침, 형광펜 띠, 흐림·JPEG
- 마침표·쉼표는 칸 왼쪽 아래 구석, 따옴표는 위쪽(여는 것은 오른쪽 위, 닫는 것은 왼쪽 위)
"""
from __future__ import annotations

import cv2
import numpy as np

V = 64
LO, HI = 6.2, 57.8          # 칸 경계 위치(px)
CS = HI - LO                # 칸 크기(px)


def _paper(rng: np.random.Generator) -> np.ndarray:
    base = rng.uniform(200, 252)
    img = np.full((V, V), base, np.float32)
    if rng.random() < 0.5:  # 조명 기울기
        gx, gy = rng.uniform(-25, 25, 2)
        yy, xx = np.mgrid[0:V, 0:V] / V
        img += gx * (xx - 0.5) + gy * (yy - 0.5)
    img += rng.normal(0, rng.uniform(1, 6), img.shape)
    return img


def _grid_lines(img: np.ndarray, rng: np.random.Generator) -> None:
    if rng.random() < 0.08:
        return  # 선이 지워진 칸(빨간 선 원고지)
    dark = rng.uniform(15, 110)
    t = int(rng.choice([1, 1, 2, 2, 3]))
    # 실제 사진: 원근·휜 종이·칸 찾기 오차로 선이 칸 안쪽으로 밀리거나(최대 ~8px) 비스듬함(112204에서 '1' 오인)
    hard = rng.random() < 0.35
    spread = 4.5 if hard else 1.5
    tilt = rng.normal(0, 3.5 if hard else 0.8)   # 64px 동안 x가 이만큼 바뀜
    lines = np.zeros((V, V), np.float32)
    for vertical in (True, False):
        for base in (LO, HI):
            if rng.random() > 0.95:
                continue
            p = base + rng.normal(0, spread)
            d = tilt + rng.normal(0, 0.5)
            a, b = p - d / 2, p + d / 2
            pts = ((a, -2), (b, V + 2)) if vertical else ((-2, a), (V + 2, b))
            cv2.line(lines, tuple(int(round(v * 4)) for v in pts[0]), tuple(int(round(v * 4)) for v in pts[1]),
                     float(rng.uniform(0.6, 1.0)), t, cv2.LINE_AA, shift=2)
            if rng.random() < 0.06:  # 겹선(인쇄 원고지의 굵은 테두리·두 장 겹침)
                q = rng.uniform(2.5, 5) * rng.choice([-1, 1])
                pts2 = tuple((x + q, y) if vertical else (x, y + q) for x, y in pts)
                cv2.line(lines, tuple(int(round(v * 4)) for v in pts2[0]), tuple(int(round(v * 4)) for v in pts2[1]),
                         float(rng.uniform(0.4, 0.9)), 1, cv2.LINE_AA, shift=2)
    img -= dark * lines


def _ink_from_glyph(glyph: np.ndarray) -> np.ndarray:
    """흰 바탕 검은 글자(uint8) → 잉크 농도 0~1."""
    return 1.0 - glyph.astype(np.float32) / 255.0


def _place(canvas_ink: np.ndarray, ink: np.ndarray, box: tuple[float, float, float, float],
           rng: np.random.Generator, rot: float = 6.0) -> None:
    """ink(정사각 아닌 것도 됨)를 box=(x, y, w, h) 안에 비율 유지해 넣는다(약간 회전·기울임)."""
    x, y, w, h = box
    ih, iw = ink.shape
    s = min(w / iw, h / ih)
    a = np.deg2rad(rng.uniform(-rot, rot))
    sh = rng.uniform(-0.15, 0.15)
    cx, cy = iw / 2, ih / 2
    m = np.array([[s * np.cos(a), -s * np.sin(a) + sh * s, 0],
                  [s * np.sin(a), s * np.cos(a), 0]], np.float32)
    m[:, 2] = np.array([x + w / 2, y + h / 2]) - m[:, :2] @ np.array([cx, cy])
    warped = cv2.warpAffine(ink, m, (V, V), flags=cv2.INTER_LINEAR, borderValue=0)
    np.maximum(canvas_ink, warped, out=canvas_ink)


def _stroke(ink: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    r = rng.random()
    if r < 0.2:
        ink = cv2.dilate(ink, np.ones((2, 2), np.uint8))
    elif r < 0.35:
        ink = cv2.erode(ink, np.ones((2, 2), np.uint8))
    return ink


def _glyph_box(rng: np.random.Generator, scale=(0.5, 0.95), jitter=0.12) -> tuple[float, float, float, float]:
    sz = CS * rng.uniform(*scale)
    w = sz * rng.uniform(0.8, 1.1)
    h = sz * rng.uniform(0.85, 1.1)
    cx = (LO + HI) / 2 + rng.normal(0, CS * jitter / 2)
    cy = (LO + HI) / 2 + rng.normal(0, CS * jitter / 2)
    return cx - w / 2, cy - h / 2, w, h


def dot(rng: np.random.Generator) -> np.ndarray:
    """마침표: 작은 점(손으로 찍은 모양)."""
    s = 24
    img = np.zeros((s, s), np.float32)
    r = rng.uniform(2.5, 6)
    cv2.ellipse(img, (s // 2, s // 2), (int(r), int(r * rng.uniform(0.7, 1.2))), rng.uniform(0, 180), 0, 360, 1.0, -1)
    return img


def comma(rng: np.random.Generator) -> np.ndarray:
    """쉼표: 위가 굵고 아래로 휘는 짧은 획."""
    s = 32
    img = np.zeros((s, s), np.float32)
    r = rng.uniform(2.5, 4.5)
    cv2.circle(img, (16, 10), int(r), 1.0, -1)
    pts = np.array([[16 + r * 0.6, 10], [16 + rng.uniform(0, 3), 18], [16 - rng.uniform(2, 6), 26]], np.int32)
    cv2.polylines(img, [pts], False, 1.0, int(rng.integers(2, 4)))
    return img


def quote_mark(rng: np.random.Generator, double: bool) -> np.ndarray:
    """따옴표: 짧은 사선 1~2개(손글씨에서는 대개 짧은 빗금 모양)."""
    s = 32
    img = np.zeros((s, s), np.float32)
    xs = [10, 20] if double else [15]
    th = int(rng.integers(2, 4))
    for x in xs:
        x0 = x + rng.normal(0, 1)
        cv2.line(img, (int(x0 + rng.uniform(0, 3)), 6), (int(x0 - rng.uniform(0, 3)), int(rng.uniform(16, 24))), 1.0, th)
    return img


class Synth:
    """칸 이미지 합성기. glyphs: {글자: [글자 이미지(uint8, 흰 바탕)...]}"""

    def __init__(self, glyphs: dict[str, list[np.ndarray]], seed: int | None = None):
        self.glyphs = glyphs
        self.keys = list(glyphs)
        self.rng = np.random.default_rng(seed)

    def _g(self, ch: str) -> np.ndarray | None:
        pool = self.glyphs.get(ch)
        if not pool:
            return None
        return _ink_from_glyph(pool[self.rng.integers(len(pool))])

    def _neighbors(self, ink: np.ndarray, deep: bool = False) -> None:
        """이웃 칸 글자 일부가 가장자리로 들어옴."""
        rng = self.rng
        for _ in range(int(rng.integers(0, 3))):
            g = self._g(self.keys[rng.integers(len(self.keys))])
            if g is None:
                continue
            side = rng.integers(4)
            sz = CS * rng.uniform(0.6, 0.95)
            off = CS * (rng.uniform(0.55, 0.95) if deep else rng.uniform(0.75, 0.95))  # deep: 칸 찾기 밀림·큰 글씨
            cx, cy = (LO + HI) / 2, (LO + HI) / 2
            cx += [-off, off, 0, 0][side] + rng.normal(0, 3)
            cy += [0, 0, -off, off][side] + rng.normal(0, 3)
            _place(ink, g, (cx - sz / 2, cy - sz / 2, sz, sz), rng)

    def _punct_ink(self, p: str, ink: np.ndarray, closing: bool = True) -> None:
        """부호를 원고지 자리에 넣는다."""
        rng = self.rng
        if p == ".":
            g = dot(rng)
            box = (LO + CS * rng.uniform(0.0, 0.35), LO + CS * rng.uniform(0.6, 0.85), CS * 0.35, CS * 0.35)
            _place(ink, g, box, rng, rot=0)
        elif p == ",":
            g = comma(rng)
            box = (LO + CS * rng.uniform(0.0, 0.35), LO + CS * rng.uniform(0.5, 0.75), CS * 0.4, CS * 0.45)
            _place(ink, g, box, rng)
        elif p in ("'", '"'):
            g = self._g(p) if rng.random() < 0.3 else None
            g = g if g is not None else quote_mark(rng, p == '"')
            x = LO + (CS * rng.uniform(-0.05, 0.25) if closing else CS * rng.uniform(0.45, 0.7))
            _place(ink, g, (x, LO + CS * rng.uniform(-0.05, 0.15), CS * 0.4, CS * 0.4), rng)
        else:  # ? !
            g = self._g(p)
            if g is not None:
                _place(ink, g, _glyph_box(rng, (0.45, 0.85)), rng)

    def render(self, main: str, suffix: str = "") -> np.ndarray:
        """main: "" 빈칸 / 글자 / 두 자리 숫자 / 부호, suffix: 붙은 부호."""
        rng = self.rng
        img = _paper(rng)
        _grid_lines(img, rng)
        ink = np.zeros((V, V), np.float32)
        if main in (".", ",", "'", '"', "?", "!"):
            self._punct_ink(main, ink, closing=rng.random() < 0.5)
        elif len(main) == 2 and main.isdigit():  # 한 칸 두 자: 좌우로
            for k, ch in enumerate(main):
                g = self._g(ch)
                if g is not None:
                    w = CS * rng.uniform(0.32, 0.45)
                    x = LO + CS * (0.08 + 0.45 * k) + rng.normal(0, 1.5)
                    _place(ink, g, (x, LO + CS * rng.uniform(0.1, 0.3), w, CS * rng.uniform(0.45, 0.7)), rng)
        elif main:
            g = self._g(main)
            if g is not None:
                box = _glyph_box(rng, (0.4, 0.75) if suffix else (0.5, 1.0))
                if suffix:  # 글자는 왼쪽 위로 비키고 부호가 오른쪽 아래
                    box = (box[0] - CS * 0.1, box[1] - CS * 0.08, box[2], box[3])
                _place(ink, _stroke(g, rng), box, rng)
        for k, p in enumerate(suffix):
            if p in ".,":
                g = dot(rng) if p == "." else comma(rng)
                _place(ink, g, (LO + CS * rng.uniform(0.6, 0.8), LO + CS * rng.uniform(0.6, 0.8),
                                CS * 0.3, CS * 0.35), rng, rot=0)
            elif p in "'\"":
                g = quote_mark(rng, p == '"')
                _place(ink, g, (LO + CS * rng.uniform(0.55, 0.75), LO + CS * rng.uniform(-0.05, 0.1),
                                CS * 0.35, CS * 0.35), rng)
            else:
                g = self._g(p)
                if g is not None:
                    _place(ink, g, (LO + CS * 0.55, LO + CS * 0.2, CS * 0.4, CS * 0.7), rng)
        blank = not main and not suffix
        if rng.random() < (0.5 if blank else 0.35):
            self._neighbors(ink, deep=blank and rng.random() < 0.5)
        # 잉크 → 밝기: 연필(옅음)~펜(진함)
        strength = rng.uniform(80, 210)
        img -= strength * np.clip(ink, 0, 1)
        if blank and rng.random() < 0.12:  # 빨간 V를 지운 자국: 옅은 회색/흰 V
            vv = np.zeros((V, V), np.float32)
            x0, y0 = rng.uniform(14, 30), rng.uniform(16, 30)
            w_, h_ = rng.uniform(12, 24), rng.uniform(12, 24)
            pts = np.array([[x0, y0], [x0 + w_ * 0.4, y0 + h_], [x0 + w_, y0 - h_ * 0.2]]) * 4
            cv2.polylines(vv, [pts.astype(np.int32)], False, 1.0, int(rng.integers(2, 5)), cv2.LINE_AA, shift=2)
            img += rng.uniform(-25, 20) * cv2.GaussianBlur(vv, (3, 3), 0)
        if rng.random() < (0.35 if blank else 0.12) and self.keys:  # 뒷면 비침: 좌우 뒤집힌 옅은 글자
            g = self._g(self.keys[rng.integers(len(self.keys))])
            if g is not None:
                ghost = np.zeros((V, V), np.float32)
                _place(ghost, g[:, ::-1], _glyph_box(rng), rng)
                img -= rng.uniform(15, 45) * cv2.GaussianBlur(ghost, (5, 5), rng.uniform(0.8, 2.0))
        if rng.random() < 0.06:  # 형광펜 띠(회색에서는 넓은 옅은 띠)
            y = int(rng.uniform(10, 50))
            img[y:y + int(rng.uniform(6, 20)), :] -= rng.uniform(15, 50)
        if rng.random() < 0.03:  # 그림자·진한 바탕
            img -= rng.uniform(40, 100)
        if rng.random() < 0.4:
            img = cv2.GaussianBlur(img, (3, 3), rng.uniform(0.3, 1.2))
        if rng.random() < 0.3:  # 저해상도 사진
            f = rng.uniform(0.35, 0.7)
            small = cv2.resize(img, (int(V * f), int(V * f)), interpolation=cv2.INTER_AREA)
            img = cv2.resize(small, (V, V), interpolation=cv2.INTER_LINEAR)
        out = np.clip(img, 0, 255).astype(np.uint8)
        if rng.random() < 0.3:
            q = int(rng.uniform(30, 85))
            out = cv2.imdecode(cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, q])[1], cv2.IMREAD_GRAYSCALE)
        return out
