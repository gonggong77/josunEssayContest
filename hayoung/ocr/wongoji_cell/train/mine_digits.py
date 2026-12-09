"""AI Hub 문장 손글씨에서 숫자 한 자씩 잘라내기 (강제 정렬).

문장 이미지(한 줄, 높이 약 180px)에는 정답 문장만 있고 글자 위치가 없다.
1. 잉크 연결 요소 → 가로로 겹치는 것끼리 묶어 '덩어리'(x 순서)
2. 연속된 덩어리 1~K개 묶음마다 칸 분류기(aihub_dry3)로 글자 확률을 구한다
3. 정답 문장(공백 제외)의 글자 순서대로 덩어리를 나누는 DP: 점수 = log P(정답 글자 | 묶음)
   (잡티 덩어리는 벌점을 주고 건너뛸 수 있음, 목록 밖 글자(괄호·%·영문)는 고정 점수)
4. 숫자에 배정된 묶음을 꼭 맞게 잘라 pack_glyphs.fit()으로 64×64 → npz

사용: python mine_digits.py <AI Hub 01.손글씨 폴더> <분류기 best.pt> <출력.npz> [--limit N]
출력 npz: images, labels, source(aihub_sent:<image_id>), score(그 숫자 log P), line_score(문장 평균 log P), aspect
- <출력>_raw.npz: 거르기 전 전부 / <출력>.npz: 걸러낸 것(학습용)
- 거르기 기준(2026-12-07, 200문장 521자 눈 검수): score >= -3, line_score >= -2.5, aspect(가로/세로) <= 1.6
  · 문장 점수 < -2.5, 숫자 점수 < -4 구간은 절반만 맞음 / -4~-2는 85~90% / 그 위는 거의 다 맞음
  · 넓은 것: 넓게 쓴 '2'는 맞고 이어 쓴 '20'·'2000'은 1.6 넘음
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
import zipfile
from pathlib import Path

import cv2
import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from charset import MAIN, MAIN_ID  # noqa: E402
from model import CellNet  # noqa: E402
from pack_glyphs import fit  # noqa: E402

K = 5                 # 한 글자가 차지할 수 있는 최대 덩어리 수
SKIP = -6.0           # 덩어리 하나를 잡티로 건너뛰는 벌점
OOV = -3.0            # 목록 밖 글자(괄호 등) 점수, 덩어리 2개까지
MIN_AREA = 12         # 이보다 작은 연결 요소는 버림(마침표는 이보다 큼)
MIN_SCORE, MIN_LINE, MAX_ASPECT = -3.0, -2.5, 1.6
QUOTES = str.maketrans({"“": '"', "”": '"', "‘": "'", "’": "'"})


def blobs(gray: np.ndarray):
    """→ (라벨 이미지, 덩어리 목록[(x0, x1, [요소 id...])], 잉크 띠 (y0, y1))."""
    t, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    t = min(t, 170)
    bw = (gray < t).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(bw, connectivity=8)
    comps = [(st[i, 0], st[i, 0] + st[i, 2], i) for i in range(1, n) if st[i, 4] >= MIN_AREA]
    if not comps:
        return lab, [], (0, gray.shape[0])
    comps.sort()
    out = []
    for x0, x1, i in comps:
        if out:
            bx0, bx1, ids = out[-1]
            ov = min(bx1, x1) - max(bx0, x0)
            if ov > 0.5 * min(x1 - x0, bx1 - bx0):
                out[-1] = (min(bx0, x0), max(bx1, x1), ids + [i])
                continue
        out.append((x0, x1, [i]))
    ys = np.nonzero(np.isin(lab, [c[2] for c in comps]))[0]
    y0, y1 = np.percentile(ys, 2), np.percentile(ys, 98)
    return lab, out, (int(y0), int(y1) + 1)


def group_crop(gray, lab, ids, x0, x1, pad=2):
    """묶음 요소만 남긴(나머지는 흰색) 영역: (잘린 회색, 마스크, 원래 x0, y0)."""
    xa, xb = max(0, x0 - pad), min(gray.shape[1], x1 + pad)
    g = gray[:, xa:xb]
    m = np.isin(lab[:, xa:xb], ids)
    m = cv2.dilate(m.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
    return np.where(m, g, 255).astype(np.uint8), m, xa


def view(gray, lab, ids, x0, x1, band) -> np.ndarray:
    """분류기 입력: 잉크 띠 높이 기준 정사각 창(글자는 칸 안쪽 약 75%) → 64×64."""
    g, _, xa = group_crop(gray, lab, ids, x0, x1)
    b0, b1 = band
    side = max(b1 - b0, x1 - x0) / 0.75
    cx, cy = (x0 + x1) / 2 - xa, (b0 + b1) / 2
    m = np.float32([[51.6 / side, 0, 32 - cx * 51.6 / side], [0, 51.6 / side, 32 - cy * 51.6 / side]])
    return cv2.warpAffine(g, m, (64, 64), flags=cv2.INTER_AREA, borderValue=255)


def tight(gray, lab, ids, x0, x1):
    g, m, _ = group_crop(gray, lab, ids, x0, x1, pad=0)
    ys, xs = np.nonzero(m)
    return g[ys.min():ys.max() + 1, xs.min():xs.max() + 1]


def align(chars: list[str], S: dict, m: int):
    """DP. S[(start, k)] = 글자별 log P 벡터(MAIN). → [(start, k)] 글자마다, 총점."""
    n = len(chars)
    NEG = -1e9
    f = np.full((n + 1, m + 1), NEG)
    back = np.zeros((n + 1, m + 1), np.int64)  # 0=건너뜀, k>0=묶음 크기
    f[0, 0] = 0
    ids = np.array([MAIN_ID.get(c, -1) for c in chars])
    oov = ids < 0
    for j in range(1, m + 1):
        f[:, j] = f[:, j - 1] + SKIP
        back[:, j] = 0
        for k in range(1, min(K, j) + 1):
            st = j - k
            lp = S.get((st, k))
            if lp is None:
                continue
            sc = np.where(oov, OOV if k <= 2 else NEG, lp[np.maximum(ids, 0)])
            cand = f[:-1, st] + sc
            better = cand > f[1:, j]
            f[1:, j] = np.where(better, cand, f[1:, j])
            back[1:, j] = np.where(better, k, back[1:, j])
    if f[n, m] <= NEG / 2:
        return None, NEG
    path, i, j = [], n, m
    while i > 0:
        k = back[i, j]
        if k == 0:
            j -= 1
        else:
            path.append((j - k, int(k)))
            i, j = i - 1, j - k
    return path[::-1], float(f[n, m])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("root")
    ap.add_argument("ckpt")
    ap.add_argument("out")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()
    root = Path(a.root)
    dev = "cuda" if torch.cuda.is_available() else "cpu"
    ck = torch.load(a.ckpt, map_location=dev, weights_only=False)
    assert ck["cfg"]["main"] == MAIN
    net = CellNet(width=ck["cfg"]["width"]).to(dev).eval()
    net.load_state_dict(ck["model"])

    ann = json.load(open(root / "handwriting_data_info_clean.json", encoding="utf-8"))["annotations"]
    want = {}
    for x in ann:
        t = x["text"].translate(QUOTES)
        if x["attributes"]["type"] == "문장" and re.search(r"[0-9]", t):
            chars = [c for c in t if not c.isspace()]
            if sum(c not in MAIN_ID for c in chars) <= 2:
                want[x["image_id"]] = chars
    print(f"숫자 든 문장(목록 밖 글자 2개 이하): {len(want)}", flush=True)

    imgs, labels, srcs, scores, lines, asps = [], [], [], [], [], []
    done = fail = 0
    t0 = time.time()
    for zn in sorted(root.glob("*_handwriting_sentence_images.zip")):
        with zipfile.ZipFile(zn) as zf:
            for name in zf.namelist():
                iid = name.rsplit("/", 1)[-1][:-4]
                if not name.endswith(".png") or iid not in want:
                    continue
                if a.limit and done >= a.limit:
                    break
                done += 1
                chars = want[iid]
                gray = cv2.imdecode(np.frombuffer(zf.read(name), np.uint8), cv2.IMREAD_GRAYSCALE)
                if gray is None:
                    fail += 1
                    continue
                lab, bl, band = blobs(gray)
                m = len(bl)
                if m < len(chars) or m > 3 * len(chars):
                    fail += 1
                    continue
                keys, views = [], []
                for st in range(m):
                    for k in range(1, K + 1):
                        if st + k > m:
                            break
                        x0, x1 = bl[st][0], bl[st + k - 1][1]
                        if k > 1 and x1 - x0 > 1.8 * (band[1] - band[0]):
                            break
                        ids = [i for b in bl[st:st + k] for i in b[2]]
                        keys.append((st, k, ids, x0, x1))
                        views.append(view(gray, lab, ids, x0, x1, band))
                with torch.no_grad():
                    x = torch.from_numpy(np.stack(views)).float().div(255).sub(0.5).div(0.5).unsqueeze(1).to(dev)
                    lp = net(x)[0].log_softmax(1).cpu().numpy()
                S = {(st, k): lp[q] for q, (st, k, *_r) in enumerate(keys)}
                path, total = align(chars, S, m)
                if path is None:
                    fail += 1
                    continue
                kd = {(st, k): (ids, x0, x1) for st, k, ids, x0, x1 in keys}
                line = total / len(chars)
                for c, (st, k) in zip(chars, path):
                    if c.isdigit():
                        ids, x0, x1 = kd[(st, k)]
                        tc = tight(gray, lab, ids, x0, x1)
                        g = fit(tc)
                        if g is None:
                            continue
                        asps.append(tc.shape[1] / tc.shape[0])
                        imgs.append(g); labels.append(c); srcs.append(f"aihub_sent:{iid}")
                        scores.append(float(S[(st, k)][MAIN_ID[c]])); lines.append(line)
                if done % 500 == 0:
                    print(f"  {done}장, 숫자 {len(imgs)}, 실패 {fail}, {time.time() - t0:.0f}s", flush=True)
        if a.limit and done >= a.limit:
            break
    d = dict(images=np.stack(imgs), labels=np.array(labels), source=np.array(srcs),
             score=np.array(scores, np.float32), line_score=np.array(lines, np.float32), aspect=np.array(asps, np.float32))
    out = Path(a.out)
    np.savez_compressed(out.with_name(out.stem + "_raw.npz"), **d)
    keep = (d["score"] >= MIN_SCORE) & (d["line_score"] >= MIN_LINE) & (d["aspect"] <= MAX_ASPECT)
    np.savez_compressed(out, **{k: v[keep] for k, v in d.items()})
    per = {c: int((d["labels"][keep] == c).sum()) for c in "0123456789"}
    print(f"문장 {done}장(실패 {fail}), 숫자 {len(imgs)}장 → 거른 뒤 {int(keep.sum())}장 {per}, {time.time() - t0:.0f}s")


if __name__ == "__main__":
    main()
