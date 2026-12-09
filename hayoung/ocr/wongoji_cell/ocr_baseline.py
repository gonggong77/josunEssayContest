"""3단계 기준선: 찾은 칸마다 (1) 빈칸 판별(잉크 비율) (2) EasyOCR 한 칸 인식 → 정답 라벨과 비교.

사용: python ocr_baseline.py <사진 폴더> [--save 결과.json]
- `?` 칸(못 읽음·글자 아님)은 평가에서 뺀다.
- 112436은 5~9행 칸이 밀려 있어(휜 종이) 0~4행만 평가한다.
"""
import argparse
import json
import time
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

from cellocr import EasyOCRCell, cell_ink, ocr_input
from gridfind import find_grid
from labels import LABEL_DIR, load

SKIP_ROWS = {"20261207_112436.png": range(5, 10)}  # 칸 찾기 밀림


def kind(t: str) -> str:
    if not t:
        return "빈칸"
    if all("가" <= ch <= "힣" for ch in t):
        return "한글"
    if all(ch.isdigit() for ch in t):
        return "숫자"
    if all(unicodedata.category(ch).startswith("P") for ch in t):
        return "문장부호"
    return "섞임"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photos")
    ap.add_argument("--save")
    a = ap.parse_args()

    reader = EasyOCRCell()
    cells = []          # (image, r, c, label, ink, pred, conf)
    t_ocr, n_ocr = 0.0, 0
    for lp in sorted(LABEL_DIR.glob("*.json")):
        lab = load(lp)
        if lab.get("status") != "reviewed":
            continue
        grid, img = find_grid(Path(a.photos) / lab["image"])
        skip = SKIP_ROWS.get(lab["image"], ())
        lq = {tuple(x) for x in lab.get("literal_q", [])}
        for r, (row, lrow) in enumerate(zip(grid.rows, lab["cells"])):
            if r in skip:
                continue
            for c, truth in enumerate(lrow):
                if truth == "?" and (r, c) not in lq:
                    continue
                ink = cell_ink(img, row, c)
                t0 = time.perf_counter()
                pred, conf = reader.recognize(ocr_input(img, row, c))
                t_ocr += time.perf_counter() - t0
                n_ocr += 1
                cells.append((lab["image"], r, c, truth, ink, pred, conf))

    truth_fill = np.array([bool(x[3]) for x in cells])
    inks = np.array([x[4] for x in cells])

    # 빈칸 판별: 문턱값별 정확도 (기준선이라 같은 데이터에서 고름 → 낙관적)
    best = max(np.linspace(0.002, 0.08, 80), key=lambda t: ((inks > t) == truth_fill).mean())
    pred_fill = inks > best
    tp = int((pred_fill & truth_fill).sum()); fp = int((pred_fill & ~truth_fill).sum())
    fn = int((~pred_fill & truth_fill).sum()); tn = int((~pred_fill & ~truth_fill).sum())
    print(f"평가 칸 {len(cells)} (글자 {truth_fill.sum()}, 빈칸 {(~truth_fill).sum()})")
    print(f"[빈칸 판별] 문턱 {best:.4f}  정확도 {(tp + tn) / len(cells):.3%}  "
          f"글자→빈칸 놓침 {fn}  빈칸→글자 오인 {fp}")

    # 글자 인식: 정답이 글자인 칸만 (빈칸 판별과 분리해서 잰다)
    by_kind = defaultdict(lambda: [0, 0])
    by_img = defaultdict(lambda: [0, 0])
    confusions = Counter()
    for (im, r, c, truth, ink, pred, conf) in cells:
        if not truth:
            continue
        ok = pred == truth
        by_kind[kind(truth)][0] += ok; by_kind[kind(truth)][1] += 1
        by_img[im][0] += ok; by_img[im][1] += 1
        if not ok:
            confusions[(truth, pred)] += 1
    tot_ok = sum(v[0] for v in by_kind.values()); tot = sum(v[1] for v in by_kind.values())
    print(f"[글자 인식] 전체 {tot_ok}/{tot} = {tot_ok / tot:.1%}")
    for k, (o, n) in sorted(by_kind.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:5s} {o}/{n} = {o / n:.1%}")
    print("[사진별]")
    for im, (o, n) in by_img.items():
        print(f"  {im[-20:]:22s} {o:3d}/{n:3d} = {o / n:.1%}")
    print("[자주 틀린 것] 정답→인식:", ", ".join(f"{t}→{p or '∅'}×{n}" for (t, p), n in confusions.most_common(25)))
    print(f"[속도] 칸당 {t_ocr / n_ocr * 1000:.1f}ms (EasyOCR 인식만, {n_ocr}칸)")

    if a.save:
        Path(a.save).parent.mkdir(parents=True, exist_ok=True)
        Path(a.save).write_text(json.dumps(
            [dict(image=i, r=r, c=c, truth=t, ink=round(k, 4), pred=p, conf=round(f, 3)) for i, r, c, t, k, p, f in cells],
            ensure_ascii=False, indent=0), encoding="utf-8")


if __name__ == "__main__":
    main()
