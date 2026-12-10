"""OCR T3 채점: 빈 종이 손글씨 5장(ocr/page/data/t3)을 읽어 results/report.md와 같은 방법으로 채점한다.

- CER(공백 제외): 공백·줄바꿈을 모두 지우고 편집거리 / 정답 글자 수(전체는 글자 기준 micro). ocr/page/analyze.py의
  align·nows·sp를 그대로 불러 쓴다(원본 폴더에 바이트코드를 쓰지 않음).
- 일부러 틀린 곳 20개(data/t3.jsonl의 typos): '그대로'(틀린 글 그대로) / '고쳐 버림'(바른 글로 읽음) / '잘못 읽음'(둘 다 아님).

사용
  .venv_ocr/bin/python eval_ocr_t3.py --direct            # kohand_ocr.KoHandOCR을 직접 불러 읽기(서버 없이)
  python eval_ocr_t3.py --base http://127.0.0.1:8001      # 켜 둔 서버의 POST /ocr로 읽기(표준 라이브러리만)
"""
import argparse, base64, json, sys, time, urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
HERE = Path(__file__).resolve().parent
PAGE = HERE.parent / "ocr" / "page"
sys.path.insert(0, str(PAGE))
from analyze import align, nows, sp  # noqa: E402


def typo_class(hyp, t):
    h = sp(hyp) if t.get("mode") == "space" else nows(hyp)
    return "그대로" if t["wrong"] in h else "고쳐 버림" if t["right"] in h else "잘못 읽음"


def main():
    ap = argparse.ArgumentParser()
    g = ap.add_mutually_exclusive_group(required=True)
    g.add_argument("--direct", action="store_true")
    g.add_argument("--base")
    a = ap.parse_args()
    refs = [json.loads(l) for l in open(PAGE / "data" / "t3.jsonl", encoding="utf-8")]

    if a.direct:
        from kohand_ocr import KoHandOCR, gpu_gib
        ocr = KoHandOCR()
        print(f"적재 {ocr.load_sec}초", file=sys.stderr)
        ocr.read_answer(str(PAGE / "data" / refs[0]["image"]))      # 데우기(시간 제외)

        def read(path):
            t = time.time(); r = ocr.read_answer(path)
            return r["text"], time.time() - t, r["attempts"][0]
    else:
        gpu_gib = None

        def read(path):
            b64 = "data:image/jpeg;base64," + base64.b64encode(Path(path).read_bytes()).decode()
            req = urllib.request.Request(a.base + "/ocr", data=json.dumps({"image_b64": b64}).encode(),
                                         headers={"Content-Type": "application/json"}, method="POST")
            t = time.time()
            with urllib.request.urlopen(req, timeout=300) as r:
                js = json.loads(r.read())
            sec = time.time() - t
            assert js["status"] == "ok", js["errors"]
            return js["text"], sec, {**js["ocr"]["answer"]["attempts"][0], "engine_name": js["ocr"]["engine"]}

    rows, e_sum, n_sum, cls = [], 0, 0, {"그대로": 0, "고쳐 버림": 0, "잘못 읽음": 0}
    for r in refs:
        hyp, sec, att = read(str(PAGE / "data" / r["image"]))
        ref = nows(r["text"]); e = align(ref, nows(hyp))[1]
        e_sum += e; n_sum += len(ref)
        c = [typo_class(hyp, t) for t in r["typos"]]
        for k in c:
            cls[k] += 1
        rows.append((r["id"], e / len(ref), sec, att, [(t["wrong"], t["right"], k) for t, k in zip(r["typos"], c)], hyp))

    print("| 사진 | CER(공백 제외) | 초 | 상자 | 버린 상자 | 뺀 중복 글자 |")
    print("|---|---|---|---|---|---|")
    for i, cer, sec, att, _, _ in rows:
        print(f"| {i} | {cer:.1%} | {sec:.2f} | {att.get('boxes')} | {att.get('dropped_boxes')} | {att.get('dedup_chars')} |")
    print(f"| **전체** | **{e_sum / n_sum:.1%}** | {sum(x[2] for x in rows) / len(rows):.2f} | | | |")
    print(f"\n틀린 곳 20개: 그대로 {cls['그대로']} / 고쳐 버림 {cls['고쳐 버림']} / 잘못 읽음 {cls['잘못 읽음']}")
    if gpu_gib:
        print(f"GPU {gpu_gib()} GiB (이 프로세스, nvidia-smi)")
    print("\n틀린 곳별:")
    for i, _, _, _, ty, _ in rows:
        for w, rt, k in ty:
            print(f"  {i} {w} → {rt}: {k}")
    print("\nT3_1 출력:\n" + rows[0][5])


if __name__ == "__main__":
    main()
