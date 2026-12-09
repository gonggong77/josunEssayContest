"""글자 이미지 묶음(glyph pack) 만들기. 학습은 이 묶음만 읽는다.

묶음 형식(.npz): images (N, 64, 64) uint8 흰 바탕 검은 글자, 글자에 꼭 맞게 잘라 비율 유지 가운데 정렬
                 labels (N,) str, source (N,) str
- fonts: 이 컴퓨터 한글 폰트로 렌더링 (AI Hub 전 시험용 + 숫자·부호 보충)
- aihub: AI Hub "한국어 글자체 이미지" 손글씨 → TODO: 받은 파일 구조를 보고 read_aihub()를 채운다

사용: python pack_glyphs.py fonts <출력.npz>
      python pack_glyphs.py aihub <AI Hub 폴더> <출력.npz>
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

from charset import DIGITS, HANGUL, PUNCT

S = 64
FONT_DIR = Path("C:/Windows/Fonts")
FONTS = [  # (파일, ttc 번호). 손글씨 느낌: HMKM*(한컴 마음·매직·리듬), H2PORL/H2PORM(엽서체)
    ("malgun.ttf", 0), ("malgunsl.ttf", 0), ("gulim.ttc", 0), ("batang.ttc", 0),
    ("HMKMAMI.TTF", 0), ("HMKMMAG.TTF", 0), ("HMKMRHD.TTF", 0), ("H2PORL.TTF", 0), ("H2PORM.TTF", 0),
    ("H2GTRM.TTF", 0), ("H2MJSM.TTF", 0), ("H2HDRM.TTF", 0), ("H2SA1M.TTF", 0), ("H2GPRM.TTF", 0),
    ("Hancom Gothic Regular.ttf", 0), ("HANBatang.ttf", 0), ("HANDotum.ttf", 0),
    ("HanSantteutDotum-Regular.ttf", 0), ("NotoSansKR-VF.ttf", 0), ("NotoSerifKR-VF.ttf", 0),
]


def fit(gray: np.ndarray, size: int = S) -> np.ndarray | None:
    """흰 바탕 글자 이미지를 글자에 꼭 맞게 잘라 size×size 가운데에 비율 유지로 넣는다."""
    ys, xs = np.nonzero(gray < 128)
    if len(xs) == 0:
        return None
    crop = gray[ys.min():ys.max() + 1, xs.min():xs.max() + 1]
    h, w = crop.shape
    s = (size - 4) / max(h, w)
    crop = cv2.resize(crop, (max(1, round(w * s)), max(1, round(h * s))), interpolation=cv2.INTER_AREA)
    out = np.full((size, size), 255, np.uint8)
    h, w = crop.shape
    y, x = (size - h) // 2, (size - w) // 2
    out[y:y + h, x:x + w] = crop
    return out


def render(font: ImageFont.FreeTypeFont, ch: str) -> np.ndarray:
    im = Image.new("L", (128, 128), 255)
    ImageDraw.Draw(im).text((64, 64), ch, font=font, fill=0, anchor="mm")
    return np.array(im)


def pack_fonts() -> tuple[list[np.ndarray], list[str], list[str]]:
    chars = HANGUL + DIGITS + [p for p in PUNCT if p not in ".,"]  # 점·쉼표는 synth가 그린다
    imgs, labels, srcs = [], [], []
    for name, idx in FONTS:
        p = FONT_DIR / name
        if not p.exists():
            continue
        font = ImageFont.truetype(str(p), 96, index=idx)
        tofu = render(font, "\U0010fffd")
        n = 0
        for ch in chars:
            g = render(font, ch)
            if np.array_equal(g, tofu):
                continue
            f = fit(g)
            if f is None:
                continue
            imgs.append(f); labels.append(ch); srcs.append(f"font:{name}")
            n += 1
        print(f"{name:32s} {n}자")
    return imgs, labels, srcs


def read_aihub(root: Path):
    """AI Hub "한국어 글자체 이미지 / 01.손글씨"(2019) 음절 이미지 → (png 바이트, 글자, 작성자 정보).

    root 구조(압축 안 풀어도 됨):
      handwriting_data_info_clean.json   annotations[i] = {image_id, text, attributes{type, gender, age, job}}
      01_handwriting_syllable_images.zip  1_syllable/<image_id>.png (13.6만)
      02_handwriting_syllable_images.zip  2_syllable/<image_id>.png (59.3만)
    음절 72.9만 장은 11,172자 전체(글자당 약 65장). 정답 목록(KS X 1001 2,350자)에 있는 것만 쓴다(약 15.5만 장).
    """
    import json
    import zipfile
    keep = set(HANGUL)
    with open(root / "handwriting_data_info_clean.json", encoding="utf-8") as f:
        ann = json.load(f)["annotations"]
    want = {a["image_id"]: a for a in ann if a["attributes"]["type"] == "글자(음절)" and a["text"] in keep}
    print(f"음절 중 정답 목록 글자: {len(want)}장")
    for zname in sorted(root.glob("*_handwriting_syllable_images.zip")):
        with zipfile.ZipFile(zname) as zf:
            for n in zf.namelist():
                iid = n.rsplit("/", 1)[-1][:-4]
                if n.endswith(".png") and iid in want:
                    a = want[iid]
                    yield zf.read(n), a["text"], f"aihub:{a['attributes'].get('gender', '')}{a['attributes'].get('age', '')}"


def pack_aihub(root: Path):
    imgs, labels, srcs = [], [], []
    for k, (data, ch, src) in enumerate(read_aihub(root)):
        g = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_GRAYSCALE)
        if g is None:
            continue
        h, w = g.shape  # 가장자리에 남은 상자 테두리 선 제거(4%)
        g = g[int(h * 0.04):h - int(h * 0.04), int(w * 0.04):w - int(w * 0.04)]
        f = fit(g)
        if f is not None:
            imgs.append(f); labels.append(ch); srcs.append(src)
        if k % 20000 == 0:
            print(f"  {k}장", flush=True)
    return imgs, labels, srcs


def save(out: Path, imgs, labels, srcs):
    np.savez_compressed(out, images=np.stack(imgs), labels=np.array(labels), source=np.array(srcs))
    print(f"저장 {out}: {len(imgs)}장, 글자 {len(set(labels))}종")


if __name__ == "__main__":
    if sys.argv[1] == "fonts":
        save(Path(sys.argv[2]), *pack_fonts())
    elif sys.argv[1] == "aihub":
        save(Path(sys.argv[3]), *pack_aihub(Path(sys.argv[2])))
