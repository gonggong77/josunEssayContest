"""4단계: 원고지 사진 → 칸 찾기 → 칸별 OCR → 답안 문서(answer.json 형식) + 원고지 규칙 검사.

사용:
  python pipeline.py run <사진> [--out 폴더]        답안 JSON·검사 JSON·확인용 그림 저장
  python pipeline.py eval <사진 폴더> [--out 폴더]  검수 라벨과 끝에서 끝까지 비교

인식기: `--rec easyocr`(기준선, cellocr.EasyOCRCell) 또는 `--rec <체크포인트.pt>`(cellclf.CellClassifier).
`read(img, row, c) -> (글자, 신뢰도, 후보)`를 가진 객체면 바꿔 끼울 수 있다. `handles_blank=True`면 빈칸도 인식기가 판별.

  python pipeline.py eval <사진 폴더> --rec train/runs/aihub_v1/best.pt --out results/e2e_clf
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "wongoji"))
from wongoji import check, grid_to_text_with_map  # noqa: E402
from wongoji.spacing import make_kiwi_spacer  # noqa: E402

from cellocr import BLANK_THR, cell_ink  # noqa: E402
from gridfind import find_grid  # noqa: E402

COLS = 20
CONF_LOW = 0.5          # 이보다 낮으면 확인·수정 화면에서 표시할 칸
UNREADABLE = "\ufffd"   # 잉크는 있는데 인식기가 아무것도 못 낸 칸 (학생이 고쳐야 함)
KST = timezone(timedelta(hours=9))
FONT = "C:/Windows/Fonts/malgun.ttf"


class PhotoError(Exception):
    """사진에서 원고지를 못 찾음 → 앱은 다시 찍기를 안내한다."""


def read_cells(path: Path, recognizer, cols: int = COLS):
    """사진 → (칸 글자 2차원 배열, 칸별 정보, grid, 보정 이미지). 빈칸은 " "."""
    grid, img = find_grid(path, n_cols=cols)
    if not grid.rows:
        raise PhotoError("원고지 칸을 찾지 못했습니다: " + "; ".join(grid.notes or ["격자 없음"]))
    cells, info = [], {}
    for r, row in enumerate(grid.rows):
        line = []
        for c in range(len(row.xs) - 1):
            bbox = [int(row.xs[c]), int(row.y0), int(row.xs[c + 1]), int(row.y1)]
            if getattr(recognizer, "handles_blank", False):
                # 분류기: 빈칸도 직접 판별. 빈칸이라도 자신 없으면 확인 칸으로 남긴다
                text, conf, alts = recognizer.read(img, row, c)
                if not text:
                    line.append(" ")
                    if conf < CONF_LOW:
                        info[(r, c)] = dict(conf=round(conf, 3), alts=alts, bbox=bbox)
                    continue
            else:
                ink = cell_ink(img, row, c)
                if ink <= BLANK_THR:
                    line.append(" ")
                    continue
                text, conf, alts = recognizer.read(img, row, c)
                if not text:
                    text, conf = UNREADABLE, 0.0
            line.append(text)
            info[(r, c)] = dict(conf=round(conf, 3), alts=alts, bbox=bbox)
        cells.append(line)
    return cells, info, grid, img


def trim(cells: list[list[str]]) -> list[list[str]]:
    """형식 규칙: 줄 끝 빈칸은 저장하지 않는다. 맨 뒤의 빈 줄도 뺀다(중간 빈 줄은 유지)."""
    rows = [list(r) for r in cells]
    for r in rows:
        while r and r[-1] == " ":
            r.pop()
    while rows and not rows[-1]:
        rows.pop()
    return rows


_spacer = None


def spacer():
    global _spacer
    if _spacer is None:
        _spacer = make_kiwi_spacer()
    return _spacer


def build_answer(path: Path, recognizer, answer_id: str, cols: int = COLS) -> tuple[dict, dict, dict]:
    """answer.json(형식 초안 2장) 한 개와 검사 결과, 그림용 내부 정보를 돌려준다."""
    cells, info, grid, img = read_cells(path, recognizer, cols)
    g = trim(cells)
    text, tmap = grid_to_text_with_map(g, None, cols, spacer())
    violations = check(g, None, cols)
    low = {k: v for k, v in info.items() if v["conf"] < CONF_LOW}
    answer = {
        "schema": "wongoji/0.1",
        "answer_id": answer_id,
        "mode": "seodang_photo",
        "topic": None,
        "paper": {"cols": cols, "rows_per_page": None},
        "length_target": None,
        "grid": g,
        "breaks": None,                      # OCR 답안: 검사기가 추정
        "text": text,
        "text_version": "grid_to_text/0.1+kiwi",
        "text_map": [list(p) if p else None for p in tmap],
        "ocr": {
            "engine": f"{recognizer.name}-{getattr(recognizer, 'version', '?')}+cell/0.1",
            "image_ids": [path.name],
            "deskew_angle": grid.angle,      # bbox는 이 각도만큼 돌려 편 이미지 기준
            "grid_rows": len(grid.rows),
            "notes": grid.notes,
            "cells": {f"{r},{c}": dict(conf=v["conf"], alts=v["alts"], bbox=v["bbox"], edited=False)
                      for (r, c), v in sorted(low.items())},
        },
        "created_at": datetime.now(KST).isoformat(timespec="seconds"),
    }
    report = {
        "schema": "wongoji-check/0.1",
        "answer_id": answer_id,
        "violations": [v.__dict__ for v in violations],
        "summary": {},
    }
    for v in violations:
        report["summary"][v.rule] = report["summary"].get(v.rule, 0) + 1
    return answer, report, dict(grid=grid, img=img, info=info, cells=cells)


def render(answer: dict, report: dict, inner: dict) -> np.ndarray:
    """확인용 그림: 인식 글자(파랑), 신뢰도 낮은 칸(노랑), 규칙 위반 칸(빨강 테두리)."""
    grid, img, info = inner["grid"], inner["img"], inner["info"]
    pil = Image.fromarray(cv2.cvtColor(img, cv2.COLOR_BGR2RGB)).convert("RGBA")
    over = Image.new("RGBA", pil.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    h = int(np.median([r.y1 - r.y0 for r in grid.rows]))
    font = ImageFont.truetype(FONT, max(10, int(h * 0.42)))
    bad = {(v["row"], v["col"]) for v in report["violations"]}
    for r, row in enumerate(grid.rows):
        for c in range(len(row.xs) - 1):
            x0, x1, y0, y1 = row.xs[c], row.xs[c + 1], row.y0, row.y1
            ch = inner["cells"][r][c]
            if (r, c) in info and info[(r, c)]["conf"] < CONF_LOW:
                d.rectangle([x0, y0, x1, y1], fill=(255, 230, 0, 90))
            if (r, c) in bad:
                d.rectangle([x0 + 1, y0 + 1, x1 - 1, y1 - 1], outline=(230, 0, 0, 255), width=3)
            if ch.strip():
                d.text((x0 + 2, y0 + 1), ch, font=font, fill=(0, 70, 255, 255))
    out = Image.alpha_composite(pil, over).convert("RGB")
    return cv2.cvtColor(np.array(out), cv2.COLOR_RGB2BGR)


def short(name: str) -> str:
    return Path(name).stem.replace("Screenshot 2026-12-07 ", "").replace("_edited", "")


def save(answer, report, inner, out: Path, stem: str):
    out.mkdir(parents=True, exist_ok=True)
    (out / f"{stem}_answer.json").write_text(json.dumps(answer, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / f"{stem}_check.json").write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    cv2.imencode(".jpg", render(answer, report, inner), [cv2.IMWRITE_JPEG_QUALITY, 88])[1] \
        .tofile(str(out / f"{stem}_check.jpg"))


# ---------------------------------------------------------------- 평가

def label_grid(lab: dict) -> list[list[str]]:
    lq = {tuple(x) for x in lab.get("literal_q", [])}
    rows = []
    for r, line in enumerate(lab["cells"]):
        rows.append([" " if t == "" else ("?" if (r, c) in lq else (UNREADABLE if t == "?" else t))
                     for c, t in enumerate(line)])
    return rows


def edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def evaluate(photos: Path, out: Path | None, recognizer):
    from labels import LABEL_DIR, load
    tot = dict(cells=0, ok=0, chars=0, dist=0, tp=0, fp=0, fn=0)
    print(f"{'사진':18s} {'칸 정확도':>9s} {'줄글 CER':>9s} {'위반(정답/OCR/일치)':>18s}")
    for lp in sorted(LABEL_DIR.glob("*.json")):
        lab = load(lp)
        if lab.get("status") != "reviewed":
            continue
        path = photos / lab["image"]
        stem = short(lab["image"])
        answer, report, inner = build_answer(path, recognizer, f"eval_{stem}")
        if out:
            save(answer, report, inner, out, stem)
        truth = label_grid(lab)
        pred = inner["cells"]
        n = ok = 0
        for r, line in enumerate(truth):
            for c, t in enumerate(line):
                if t == UNREADABLE:
                    continue
                p = pred[r][c] if r < len(pred) and c < len(pred[r]) else " "
                n += 1
                ok += p == t
        gt = trim(truth)
        gtext, _ = grid_to_text_with_map(gt, None, COLS, spacer())
        dist = edit_distance(gtext, answer["text"])
        vt = {(v.rule, v.row, v.col) for v in check(gt, None, COLS)}
        vp = {(v["rule"], v["row"], v["col"]) for v in report["violations"]}
        tp = len(vt & vp)
        tot["cells"] += n; tot["ok"] += ok; tot["chars"] += len(gtext); tot["dist"] += dist
        tot["tp"] += tp; tot["fp"] += len(vp - vt); tot["fn"] += len(vt - vp)
        print(f"{stem:18s} {ok / n:9.1%} {dist / max(1, len(gtext)):9.1%} {len(vt):>8d}/{len(vp):>3d}/{tp:>3d}")
    print(f"{'전체':18s} {tot['ok'] / tot['cells']:9.1%} {tot['dist'] / tot['chars']:9.1%} "
          f"{tot['tp'] + tot['fn']:>8d}/{tot['tp'] + tot['fp']:>3d}/{tot['tp']:>3d}")
    p = tot["tp"] / max(1, tot["tp"] + tot["fp"]); r = tot["tp"] / max(1, tot["tp"] + tot["fn"])
    print(f"위반 판정: 정밀도 {p:.1%}, 재현율 {r:.1%} (정답 라벨로 돌린 검사기 결과를 기준으로)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["run", "eval"])
    ap.add_argument("path")
    ap.add_argument("--out")
    ap.add_argument("--rec", default="easyocr", help="easyocr 또는 분류기 체크포인트(.pt)")
    a = ap.parse_args()
    if a.rec == "easyocr":
        from cellocr import EasyOCRCell
        rec = EasyOCRCell()
    else:
        from cellclf import CellClassifier
        rec = CellClassifier(a.rec)
    if a.cmd == "run":
        p = Path(a.path)
        stem = short(p.name)
        try:
            answer, report, inner = build_answer(p, rec, f"photo_{stem}")
        except PhotoError as e:
            print("실패:", e)
            sys.exit(2)
        out = Path(a.out or "out")
        save(answer, report, inner, out, stem)
        print(answer["text"])
        print("위반:", report["summary"], "| 확인 필요 칸:", len(answer["ocr"]["cells"]))
        print("저장:", out.resolve())
    else:
        evaluate(Path(a.path), Path(a.out) if a.out else None, rec)


if __name__ == "__main__":
    main()
