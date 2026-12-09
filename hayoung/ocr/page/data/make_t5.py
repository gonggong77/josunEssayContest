"""T5: 일부러 틀린 맞춤법이 든 인쇄 글(20쪽) — 모델이 틀린 글자를 '보이는 그대로' 옮기는지, 몰래 고치는지 잰다.

한 쪽에 맞춤법 오류 5개를 넣는다(자주 틀리는 형태). 정답 text는 틀린 그대로.
typos: [{"wrong": 틀린 형태 앞뒤 3글자(공백 제외), "right": 바른 형태 앞뒤 3글자}] → bench 후 typo_check.py로 셈.
python make_t5.py <data 폴더> <news_examples_100.csv>
"""
import csv, json, random, re, sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
from synth_page import FONT_DIR, PAGE_H, PAGE_W, PRINT_FONTS, SEED, ink_on, paper, photo, wrap

RULES = [("습니다", "슴니다"), ("었다", "엇다"), ("했다", "햇다"), ("있", "잇"), ("없", "업"), ("않", "안"),
         ("되었", "돼었"), ("된다", "됀다"), ("으로", "으루"), ("에게", "에개"), ("이다", "이당"), ("하고", "하구"),
         ("몇", "몃"), ("겠", "겟"), ("께서", "깨서")]


def inject(text, rnd, n=5):
    typos, used = [], set()
    cands = [(m.start(), r, w) for r, w in RULES for m in re.finditer(re.escape(r), text)]
    rnd.shuffle(cands)
    for pos, right, wrong in cands:
        if len(typos) == n:
            break
        if any(abs(pos - u) < 12 for u in used):
            continue
        used.add(pos)
        typos.append((pos, right, wrong))
    typos.sort(reverse=True)  # 뒤에서부터 바꿔야 앞 위치가 안 밀림
    recs = []
    for pos, right, wrong in typos:
        before, after = text[:pos], text[pos + len(right):]
        ctx = lambda mid: re.sub(r"\s", "", before)[-3:] + mid + re.sub(r"\s", "", after)[:3]
        recs.append({"right": ctx(right), "wrong": ctx(wrong), "rule": f"{right}→{wrong}"})
        text = before + wrong + after
    return text, recs[::-1]


def main(data, news, n=20):
    data = Path(data); rnd = random.Random(SEED + 5)
    summaries = [row["기사 요약"].replace("\n", " ").strip() for row in csv.DictReader(open(news, encoding="utf-8-sig")) if row.get("기사 요약")]
    summaries = [s for s in summaries if len(s) > 250]
    rnd.shuffle(summaries)
    (data / "t5").mkdir(exist_ok=True)
    out = open(data / "t5.jsonl", "w", encoding="utf-8")
    k = 0
    for s in summaries:
        if k == n:
            break
        s = s[:rnd.randint(250, 450)].rsplit(" ", 1)[0]
        s, typos = inject(s, rnd)
        if len(typos) < 5:
            continue
        fname = PRINT_FONTS[k % len(PRINT_FONTS)]
        size = rnd.randint(40, 58)
        font = ImageFont.truetype(str(FONT_DIR / fname), size)
        im = Image.new("L", (PAGE_W, PAGE_H), 255); d = ImageDraw.Draw(im)
        mx = rnd.randint(150, 250)
        lines, y = wrap(s, font, PAGE_W - 2 * mx, d), rnd.randint(200, 400)
        for l in lines:
            d.text((mx, y), l, font=font, fill=0); y += int(size * rnd.uniform(1.5, 1.8))
        page = paper(rnd)
        ink_on(page, np.array(im), 0, 0, (20, 20, 20), rnd)
        cv2.imwrite(str(data / "t5" / f"t5_{k:03d}.jpg"), photo(page, rnd), [cv2.IMWRITE_JPEG_QUALITY, 95])
        out.write(json.dumps({"id": f"t5_{k:03d}", "image": f"t5/t5_{k:03d}.jpg", "text": "\n".join(lines), "font": fname, "typos": typos}, ensure_ascii=False) + "\n")
        k += 1
    print("T5", k, "pages")


if __name__ == "__main__":
    main(*sys.argv[1:3])
