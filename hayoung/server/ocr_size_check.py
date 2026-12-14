"""OCR 회귀 시험: T3 손글씨 사진 5장을 긴 변 2000·3000px·원본으로 보내 줄 수·글자 수·CER·빠진 구간을 비교한다.

왜: 12-14 앱 QA B3 — 앱이 사진을 긴 변 2000px로 줄여 보내면(app/src/api/services.ts shrinkToJpeg) T3_1의 한 줄
("주면 사람이 쓴 글의 가치가 떨어질 것이다. 둘째, 책임을 질 사람이")이 통째로 빠졌다. 3000px·원본에서는 빠지지 않는다.

줄이기는 앱과 같게 한다: 긴 변이 maxSide보다 크면 비율을 지켜 줄이고 JPEG 품질 90으로 다시 저장. 원본(0)은 파일 그대로.
빠진 구간: 정답 글자(공백 제외)를 OCR 결과에 맞춰 본 뒤, 연속으로 못 읽은 정답 글자의 가장 긴 길이(max_gap).
  손글씨 한 줄은 30자 안팎이라 GAP_LIMIT(12자) 이상이면 "줄 빠짐"으로 본다(글자 몇 개 잘못 읽은 것과 구별).

판정(종료 코드 1): 기대값 파일의 must_pass 크기(원본)에서
  - max_gap >= GAP_LIMIT (줄이 빠짐)  또는
  - CER이 기대값보다 CER_MARGIN(3%p) 넘게 나빠짐  또는  줄 수가 기대값보다 적음
2000·3000px은 결과를 보여 주기만 한다. 12-14 측정: 2000px은 5장 모두 줄 빠짐, 3000px도 T3_3(25자)·T3_5(15자) 빠짐.
→ 앱이 긴 변 3000px로 올려도 B3는 남는다. 원본(또는 서버 쪽 여러 크기 읽기)이 필요하다.

서버 여러 크기 읽기(kohand_ocr.read_sides, 12-14 B3 보강)를 올리기 전에는 --simulate로 흉내 낸다:
  크기마다 받은 크기 + 3000 + 4000(더 클 때만)으로 키운 사진을 따로 /ocr에 보내 글자가 가장 많은 결과를 고른다.
  시간은 서버가 잰 읽기 시간(sec.answer)의 합(사진 키우기·다시 저장 시간은 빠짐).

사용(표준 라이브러리 + Pillow):
  python ocr_size_check.py --base http://127.0.0.1:8001            # 켜 둔 서버의 POST /ocr로
  python ocr_size_check.py --base ... --simulate                    # 여러 크기 읽기를 클라이언트에서 흉내
  python ocr_size_check.py --base ... --save                        # 기대값 파일을 지금 결과로 새로 씀
"""
import argparse, base64, io, json, sys, time, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "ocr" / "page"
sys.path.insert(0, str(PAGE))
from analyze import align, nows  # noqa: E402

DATA = PAGE / "data"
EXPECT = DATA / "t3_size_expected.json"
SIZES = [2000, 3000, 0]          # 0 = 원본
MUST_PASS = [2000, 3000, 0]   # 여러 크기 읽기 뒤 기준. 한 번만 읽던 때는 3000px도 T3_3·T3_5에서 줄이 빠졌다(12-14)
GAP_LIMIT, CER_MARGIN, JPEG_QUALITY = 12, 0.03, 90


def size_name(s):
    return "원본" if s == 0 else f"{s}px"


def shrink(path, max_side):
    """앱 shrinkToJpeg와 같게: (보낼 바이트, mime, 보낸 크기)."""
    from PIL import Image, ImageOps
    raw = Path(path).read_bytes()
    img = Image.open(io.BytesIO(raw))
    if max_side == 0:
        return raw, "image/jpeg", img.size
    img = ImageOps.exif_transpose(img).convert("RGB")   # 브라우저도 회전 정보를 반영해 그린다
    s = min(1.0, max_side / max(img.size))
    if s < 1:
        img = img.resize((round(img.width * s), round(img.height * s)), Image.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=JPEG_QUALITY)
    return buf.getvalue(), "image/jpeg", img.size


def score(ref, hyp):
    """정답·OCR 글 → cer(공백 제외), max_gap(연속으로 못 읽은 정답 글자 수), gap_text(그 구간)."""
    r, h = nows(ref), nows(hyp)
    ok, dist = align(r, h)
    best, run, end = 0, 0, 0
    for i, good in enumerate(ok):
        run = 0 if good else run + 1
        if run > best:
            best, end = run, i + 1
    return {"cer": round(dist / max(len(r), 1), 4), "max_gap": best, "gap_text": r[end - best:end]}


def post_ocr(base, data, mime, timeout=300):
    b64 = f"data:{mime};base64," + base64.b64encode(data).decode()
    req = urllib.request.Request(base.rstrip("/") + "/ocr", data=json.dumps({"image_b64": b64}).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t = time.time()
    with urllib.request.urlopen(req, timeout=timeout) as r:
        js = json.loads(r.read())
    return js, round(time.time() - t, 2)


def upscale(data, side):
    """서버 kohand_ocr._scaled와 같게 키운다(BICUBIC). 다시 저장할 때 화질 손실을 줄이려고 JPEG 95."""
    from PIL import Image
    img = Image.open(io.BytesIO(data)).convert("RGB")
    s = side / max(img.size)
    img = img.resize((round(img.width * s), round(img.height * s)), Image.BICUBIC)
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=95)
    return buf.getvalue()


def simulate(base, data, wh):
    """서버 여러 크기 읽기 흉내: (고른 응답, 서버 읽기 시간 합, 고른 긴 변)."""
    from kohand_ocr import read_sides
    best, total = None, 0.0
    for side in read_sides(max(wh)):
        js, _ = post_ocr(base, data if side == max(wh) else upscale(data, side), "image/jpeg")
        total += float((js.get("sec") or {}).get("answer") or 0)
        n = len(nows(js.get("text") or ""))
        if best is None or n > best[0]:
            best = (n, js, side)
    return best[1], round(total, 2), best[2]


def measure(base, refs, sizes=SIZES, sim=False):
    out = {}
    for r in refs:
        for s in sizes:
            data, mime, wh = shrink(DATA / r["image"], s)
            if sim:
                js, sec, side = simulate(base, data, wh)
            else:
                js, sec = post_ocr(base, data, mime)
                side = None
            ans = (js.get("ocr") or {}).get("answer") or {}
            att = (ans.get("attempts") or [{}])[0]
            text = js.get("text") or ""
            out[f"{r['id']}@{size_name(s)}"] = {"id": r["id"], "size": s, "sent": list(wh), "status": js.get("status"),
                                               "boxes": att.get("boxes"), "lines": len(ans.get("lines") or []),
                                               "chars": len(nows(text)), "sec": sec,
                                               "read_side": side or ans.get("read_side"), **score(r["text"], text)}
    return out


def judge(got, expect):
    """기대값과 비교 → 실패 목록(문자열)."""
    fails = []
    for k, g in got.items():
        if g["size"] not in expect.get("must_pass", MUST_PASS):
            continue
        e = expect.get("results", {}).get(k)
        if g["status"] != "ok":
            fails.append(f"{k}: status={g['status']}")
            continue
        if g["max_gap"] >= GAP_LIMIT:
            fails.append(f"{k}: 줄 빠짐 {g['max_gap']}자 '{g['gap_text']}'")
        if e and g["cer"] > e["cer"] + CER_MARGIN:
            fails.append(f"{k}: CER {g['cer']:.1%} (기대 {e['cer']:.1%})")
        if e and g["lines"] < e["lines"]:
            fails.append(f"{k}: 줄 {g['lines']} (기대 {e['lines']})")
    return fails


def table(got):
    rows = ["| 사진 | 보낸 크기 | 고른 긴 변 | 상자 | 줄 | 글자 | CER | 가장 긴 빠진 구간 | 초 |", "|---|---|---|---|---|---|---|---|---|"]
    for k, g in got.items():
        gap = f"**{g['max_gap']}자** '{g['gap_text']}'" if g["max_gap"] >= GAP_LIMIT else f"{g['max_gap']}자"
        rows.append(f"| {g['id']} | {size_name(g['size'])} ({g['sent'][0]}×{g['sent'][1]}) | {g.get('read_side') or '-'} | {g['boxes']} | {g['lines']} | "
                    f"{g['chars']} | {g['cer']:.1%} | {gap} | {g['sec']} |")
    return "\n".join(rows)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8001")
    ap.add_argument("--save", action="store_true", help="기대값 파일을 지금 결과로 새로 씀")
    ap.add_argument("--simulate", action="store_true", help="서버 여러 크기 읽기를 클라이언트에서 흉내(배포 전)")
    a = ap.parse_args()
    refs = [json.loads(l) for l in open(DATA / "t3.jsonl", encoding="utf-8")]
    got = measure(a.base, refs, sim=a.simulate)
    print(table(got))
    b3 = [k for k, g in got.items() if g["max_gap"] >= GAP_LIMIT]
    print(f"\n줄 빠짐: {', '.join(b3) if b3 else '없음'} | 사진 한 장 읽기 최대 {max(g['sec'] for g in got.values())}초")
    if a.save:
        EXPECT.write_text(json.dumps({"made": time.strftime("%Y-%m-%d"), "base": a.base, "simulate": a.simulate, "gap_limit": GAP_LIMIT,
                                      "must_pass": MUST_PASS, "results": got}, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"기대값 저장: {EXPECT}")
        return 0
    expect = json.loads(EXPECT.read_text(encoding="utf-8")) if EXPECT.exists() else {}
    fails = judge(got, expect)
    print("\n판정: " + ("통과" if not fails else "실패\n  " + "\n  ".join(fails)))
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
