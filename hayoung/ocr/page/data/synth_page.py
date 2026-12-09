"""시험용 '사진 같은' 쪽 이미지 합성: T2(손글씨 줄 쌓기), T4(인쇄 논제).

python synth_page.py t2 <data 폴더>                 → t2/*.jpg + t2.jsonl
python synth_page.py t4 <data 폴더> <results_v3.jsonl> <news_examples_100.csv>  → t4/*.jpg + t4.jsonl

정답 text는 줄을 '\n'으로 이은 것. 사진 효과(photo)는 두 세트가 같다:
종이 질감·밝기 기울기·그림자 → 책상 배경 위에 원근 변형 → 흐림·잡음 → JPEG.
"""
import csv, json, random, sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

SEED = 20261209
FONT_DIR = Path("C:/Windows/Fonts")
PRINT_FONTS = ["malgun.ttf", "gulim.ttc", "batang.ttc", "HANBatang.ttf", "HANDotum.ttf",
               "Hancom Gothic Regular.ttf", "H2MJSM.TTF", "NotoSansKR-VF.ttf", "NotoSerifKR-VF.ttf"]
PAGE_W, PAGE_H = 2100, 2970  # A4 비율, 약 250dpi


def paper(rnd, h=PAGE_H, w=PAGE_W):
    base = np.array([rnd.uniform(225, 250)] * 3) + np.array([rnd.uniform(-6, 2), 0, rnd.uniform(-2, 6)])
    img = np.ones((h, w, 3), np.float32) * base
    noise = cv2.GaussianBlur(np.random.default_rng(rnd.randrange(1 << 30)).normal(0, 4, (h, w)).astype(np.float32), (0, 0), 1.5)
    return np.clip(img + noise[..., None], 0, 255)


def ink_on(page, gray, x, y, color, rnd):
    """흰 바탕 흑백 글씨(gray)를 page의 (x,y)에 잉크색으로 곱하기 합성."""
    a = 1 - gray.astype(np.float32) / 255
    a = np.clip(a * rnd.uniform(0.8, 1.0), 0, 1)
    h, w = a.shape
    h, w = min(h, page.shape[0] - y), min(w, page.shape[1] - x)
    a = a[:h, :w, None]
    region = page[y:y + h, x:x + w]
    page[y:y + h, x:x + w] = region * (1 - a) + np.array(color, np.float32) * a


def ink_color(rnd):
    return rnd.choice([(25, 25, 30), (40, 40, 45), (150, 40, 20), (90, 90, 95)])  # 검정, 진회색, 파랑(BGR), 연필


def photo(page, rnd):
    """쪽 이미지(BGR float) → 휴대폰 사진 같은 이미지(BGR uint8)."""
    h, w = page.shape[:2]
    # 밝기 기울기 + 부드러운 그림자
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    ang = rnd.uniform(0, 2 * np.pi)
    grad = 1 - rnd.uniform(0.05, 0.25) * (0.5 + 0.5 * (np.cos(ang) * (xx / w - 0.5) + np.sin(ang) * (yy / h - 0.5)))
    if rnd.random() < 0.5:
        cx, cy, r = rnd.uniform(0, w), rnd.uniform(0, h), rnd.uniform(0.3, 0.8) * w
        grad *= 1 - rnd.uniform(0.1, 0.3) * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * r * r))
    page = page * grad[..., None]
    # 책상 배경 위에 원근 변형
    W, H = int(w * 1.25), int(h * 1.18)
    bg = np.ones((H, W, 3), np.float32) * np.array([rnd.uniform(60, 160)] * 3) * np.array([1, rnd.uniform(0.85, 1), rnd.uniform(0.7, 1)])
    j = lambda s: rnd.uniform(-s, s)
    src = np.float32([[0, 0], [w, 0], [w, h], [0, h]])
    ox, oy = (W - w) / 2, (H - h) / 2
    k = 0.04 * w
    dst = np.float32([[ox + j(k), oy + j(k)], [ox + w + j(k), oy + j(k)], [ox + w + j(k), oy + h + j(k)], [ox + j(k), oy + h + j(k)]])
    M = cv2.getPerspectiveTransform(src, dst)
    warped = cv2.warpPerspective(page, M, (W, H), borderMode=cv2.BORDER_CONSTANT, borderValue=(-1, -1, -1))
    mask = warped[..., 0] < 0
    warped[mask] = bg[mask]
    # 휴대폰 크기로 줄이기(긴 변 2400~3200) → 흐림·잡음·JPEG
    s = rnd.uniform(2400, 3200) / max(W, H)
    img = cv2.resize(warped, (int(W * s), int(H * s)), interpolation=cv2.INTER_AREA)
    if rnd.random() < 0.6:
        img = cv2.GaussianBlur(img, (0, 0), rnd.uniform(0.4, 1.3))
    img = img + np.random.default_rng(rnd.randrange(1 << 30)).normal(0, rnd.uniform(1, 5), img.shape)
    img = np.clip(img, 0, 255).astype(np.uint8)
    ok, buf = cv2.imencode(".jpg", img, [cv2.IMWRITE_JPEG_QUALITY, rnd.randint(65, 92)])
    return cv2.imdecode(buf, cv2.IMREAD_COLOR)


def crop_ink(gray):
    """줄 이미지에서 잉크가 있는 가로 범위 + 세로 여백 조금."""
    ys, xs = np.nonzero(gray < 160)
    if len(xs) == 0:
        return gray
    y0, y1 = max(0, ys.min() - 10), min(gray.shape[0], ys.max() + 10)
    return gray[y0:y1, max(0, xs.min() - 5):xs.max() + 5]


def make_t2(data):
    data = Path(data); rnd = random.Random(SEED)
    (data / "t2").mkdir(exist_ok=True)
    out = open(data / "t2.jsonl", "w", encoding="utf-8")
    for line in open(data / "t2_lines.jsonl", encoding="utf-8"):
        p = json.loads(line)
        page = paper(rnd)
        color = ink_color(rnd)
        margin_x = rnd.randint(120, 220)
        scale = (PAGE_W - 2 * margin_x) / 3650 * rnd.uniform(0.85, 1.0)  # 원본 줄 폭 ≈ 3650
        y = rnd.randint(150, 300)
        gap = rnd.uniform(1.25, 1.8)
        for i in p["lines"]:
            g = cv2.imread(str(data / "t2_lines" / f"{i}.png"), cv2.IMREAD_GRAYSCALE)
            g = crop_ink(g)
            s = scale * rnd.uniform(0.95, 1.05)
            g = cv2.resize(g, (int(g.shape[1] * s), int(g.shape[0] * s)), interpolation=cv2.INTER_AREA)
            M = cv2.getRotationMatrix2D((g.shape[1] / 2, g.shape[0] / 2), rnd.uniform(-0.8, 0.8), 1)
            g = cv2.warpAffine(g, M, (g.shape[1], g.shape[0]), borderValue=255)
            ink_on(page, g, margin_x + rnd.randint(-15, 15), int(y), color, rnd)
            y += 180 * gap * scale
        img = photo(page, rnd)
        cv2.imwrite(str(data / "t2" / f"{p['page']}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        out.write(json.dumps({"id": p["page"], "image": f"t2/{p['page']}.jpg", "text": "\n".join(p["texts"]), "writer": p["writer"]}, ensure_ascii=False) + "\n")
    print("T2 done")


def wrap(text, font, width, draw):
    lines, cur = [], ""
    for ch in text:
        if draw.textlength(cur + ch, font=font) > width:
            # 공백에서 끊기
            cut = cur.rfind(" ")
            if cut > 0:
                lines.append(cur[:cut]); cur = cur[cut + 1:] + ch
            else:
                lines.append(cur); cur = ch
        else:
            cur += ch
    if cur.strip():
        lines.append(cur)
    return [l.strip() for l in lines]


def make_t4(data, results, news, n=30):
    data = Path(data); rnd = random.Random(SEED + 4)
    topics = []
    for line in open(results, encoding="utf-8"):
        r = json.loads(line)
        raw = r["turns"][-1]["final_raw"]
        try:
            j = json.loads(raw[raw.index("{"):raw.rindex("}") + 1])
        except Exception:
            continue
        for t in j.get("topics", []):
            q = t.get("question") or t.get("질문")
            if q: topics.append((q, t.get("instruction", "")))
    summaries = [row["기사 요약"].replace("\n", " ").strip() for row in csv.DictReader(open(news, encoding="utf-8-sig")) if row.get("기사 요약")]
    rnd.shuffle(topics); rnd.shuffle(summaries)
    (data / "t4").mkdir(exist_ok=True)
    out = open(data / "t4.jsonl", "w", encoding="utf-8")
    for k in range(n):
        q, ins = topics[k % len(topics)]
        fname = PRINT_FONTS[k % len(PRINT_FONTS)]
        size = rnd.randint(40, 58)
        font = ImageFont.truetype(str(FONT_DIR / fname), size)
        im = Image.new("L", (PAGE_W, PAGE_H), 255); d = ImageDraw.Draw(im)
        mx = rnd.randint(150, 250); width = PAGE_W - 2 * mx
        blocks = []
        if rnd.random() < 0.6:  # 제시문 있는 시험지형
            s = summaries[k % len(summaries)]
            s = s[: rnd.randint(150, 400)].rsplit(" ", 1)[0]
            blocks.append(["[제시문]"] + wrap(s, font, width, d))
        blocks.append(["[논제]"] + wrap(f"{q} {ins}".strip(), font, width, d))
        lines, y = [], rnd.randint(200, 400)
        for b in blocks:
            for l in b:
                d.text((mx, y), l, font=font, fill=0); lines.append(l); y += int(size * rnd.uniform(1.5, 1.8))
            y += size
        page = paper(rnd)
        ink_on(page, np.array(im), 0, 0, (20, 20, 20), rnd)
        img = photo(page, rnd)
        cv2.imwrite(str(data / "t4" / f"t4_{k:03d}.jpg"), img, [cv2.IMWRITE_JPEG_QUALITY, 95])
        out.write(json.dumps({"id": f"t4_{k:03d}", "image": f"t4/t4_{k:03d}.jpg", "text": "\n".join(lines), "font": fname}, ensure_ascii=False) + "\n")
    print("T4 done", len(topics), "topics")


if __name__ == "__main__":
    if sys.argv[1] == "t2":
        make_t2(sys.argv[2])
    else:
        make_t4(*sys.argv[2:5])
