"""사진 → 텍스트 OCR (KoHandOCR). ocr_worker.py가 OCR_ENGINE=kohand(기본)일 때 쓴다.

모델: KoHandOCR(huggingface gaebalja626/KoHandOCR) — 공식 PP-OCRv5_mobile_det(글줄 찾기) + 한국어 손글씨로
추가 학습한 PP-OCRv5_server_rec(글자 읽기). 설정은 모델 카드 read_page.py와 같다(~/josun/ocr_test/run_t3.py로 시험한 그대로):
방향 보정·문서 펴기·글줄 방향 분류 끔, text_rec_score_thresh=0.3.

맞춤법 교정·사전·언어 모델 같은 후처리는 하지 않는다. 모델이 읽은 글을 그대로 쓰고, 다음 두 가지만 한다.
  1) 글상자 정렬: 엔진이 돌려준 순서는 같은 줄 안에서도 높이가 조금만 달라도 뒤섞이므로(시험에서 CER 19.4%),
     글상자를 줄 단위로 묶어 위→아래, 줄 안에서는 왼쪽→오른쪽으로 다시 잇는다(1.6%).
  2) 겹친 글상자 거르기: 검출 모델이 한 글자를 두 상자에 걸쳐 잡으면 같은 글자가 두 번 나온다.
     - 다른 상자 안에 거의 다 들어가고(면적 80% 이상) 글도 그 상자 글에 들어 있는 작은 상자는 버린다.
     - 같은 줄에서 옆 상자와 겹치고, 앞 상자 글의 끝과 뒤 상자 글의 앞이 같으면(겹친 폭만큼) 뒤 상자에서 그 글자를 뺀다.

실행 환경: ~/josun/server/.venv_ocr (paddlepaddle-gpu 3.2.0 + paddleocr 3.8.0). 모델 캐시는 이 폴더의 .cache/ 안에만 둔다.
"""
import os, re, subprocess, time
from datetime import datetime, timezone, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
CACHE = HERE / ".cache"
os.environ.setdefault("PADDLE_PDX_CACHE_HOME", str(CACHE / "paddlex"))
os.environ.setdefault("HF_HOME", str(CACHE / "hf"))
os.environ.setdefault("PADDLE_PDX_DISABLE_MODEL_SOURCE_CHECK", "True")

import numpy as np  # noqa: E402
from PIL import Image, ImageOps  # noqa: E402

REPO = "gaebalja626/KoHandOCR"
REVISION = "246760d4dda0bb98457a76741f3bef8677b5ca19"   # 12.10 ocr_test에서 시험한 판
REC_SCORE_THRESH = 0.3                                  # 모델 카드 read_page.py 값
VERSION = "photo_ocr/0.1"                               # 응답 모양은 A.X VL(ocr/page/ocr_service.py)과 같다
ENGINE = f"KoHandOCR (PP-OCRv5_mobile_det + PP-OCRv5_server_rec) / {VERSION}"
ERRORS = {
    "EMPTY": "사진에서 글자를 찾지 못했어요. 글이 쓰인 종이를 다시 찍어 주세요.",
    "BAD_IMAGE": "사진 파일을 열 수 없어요. 다른 사진을 올려 주세요.",
}


def _rm_empty_paddle_dir():
    """paddle이 import 때 만드는 빈 폴더(~/.cache/paddle/dataset)를 비어 있을 때만 지운다(공용 홈에 흔적 남기지 않기)."""
    for d in (Path.home() / ".cache" / "paddle" / "dataset", Path.home() / ".cache" / "paddle"):
        try:
            d.rmdir()
        except OSError:
            pass


def gpu_gib():
    """이 프로세스의 GPU 사용량(nvidia-smi 기준, GiB)."""
    try:
        q = subprocess.run(["nvidia-smi", "--query-compute-apps=pid,used_memory", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=10).stdout
        mib = sum(int(m) for p, m in (l.split(", ") for l in q.strip().splitlines() if l) if int(p) == os.getpid())
        return round(mib / 1024, 2)
    except Exception:
        return None


def load_image(src) -> Image.Image:
    img = src if isinstance(src, Image.Image) else Image.open(src)
    img = ImageOps.exif_transpose(img)          # 휴대폰 사진의 회전 정보 반영
    return img.convert("RGB")


# ---------------- 글상자 정리(후처리 아님: 상자 순서·중복만 다룬다) ----------------
def _area(b):
    return max(0.0, b[2] - b[0]) * max(0.0, b[3] - b[1])


def _inter(a, b):
    return _area([max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])])


def _nows(s):
    return re.sub(r"\s", "", s)


def drop_contained(items):
    """다른 상자 안에 면적 80% 이상 들어가고 글도 그 상자 글에 들어 있는 작은 상자를 버린다."""
    keep = []
    for k, (t, b, s) in enumerate(items):
        dup = any(j != k and _area(b2) > _area(b) and _inter(b, b2) >= 0.8 * max(_area(b), 1e-6)
                  and _nows(t) and _nows(t) in _nows(t2) for j, (t2, b2, _) in enumerate(items))
        if not dup:
            keep.append((t, b, s))
    return keep, len(items) - len(keep)


def group_lines(items):
    """[(text, [x1,y1,x2,y2], score)] → 줄 목록. 줄 안은 왼쪽→오른쪽 (text, box).
    (ocr_test/run_t3.py의 group_lines와 같은 규칙: 높이 가운데가 앞 줄과 상자 높이 절반 안이면 같은 줄)"""
    lines = []
    for t, b, s in sorted(items, key=lambda x: (x[1][1] + x[1][3]) / 2):
        cy, h = (b[1] + b[3]) / 2, b[3] - b[1]
        if lines and abs(cy - lines[-1]["cy"]) < 0.5 * max(h, lines[-1]["h"]):
            lines[-1]["items"].append((t, b))
        else:
            lines.append({"cy": cy, "h": h, "items": [(t, b)]})
    return [sorted(L["items"], key=lambda x: x[1][0]) for L in lines]


def join_line(line):
    """줄 안 상자를 잇는다. 옆 상자와 겹치고 앞 글 끝 = 뒤 글 앞이면(겹친 폭 안에서) 뒤 글에서 그만큼 빼고 붙여 쓴다."""
    out, removed = "", 0
    prev_box = None
    for t, b in line:
        t = t.strip()
        if prev_box is not None and out:
            overlap = prev_box[2] - b[0]
            k = 0
            if overlap > 0 and t:
                cw = (b[2] - b[0]) / max(len(t), 1)        # 뒤 상자 한 글자 폭(어림)
                tail = out.rstrip()
                for n in range(min(len(tail), len(t)), 0, -1):
                    if tail[-n:] == t[:n] and overlap >= 0.5 * n * cw:
                        k = n
                        break
            if k:
                out, t, removed = out.rstrip() + t[k:], "", removed + k
            else:
                out += " "
        out += t
        prev_box = b if prev_box is None else [prev_box[0], prev_box[1], max(prev_box[2], b[2]), prev_box[3]]
    return re.sub(r"[ \t]+", " ", out).strip(), removed


def arrange(items):
    """상자 목록 → (줄 목록, 정리 기록)."""
    items, dropped = drop_contained(items)
    lines, removed = [], 0
    for line in group_lines(items):
        text, r = join_line(line)
        removed += r
        if text:
            lines.append(text)
    return lines, {"dropped_boxes": dropped, "dedup_chars": removed}


# ---------------- 여러 크기로 읽기(B3 보강, 12-14) ----------------
# 글줄 찾기 모델이 사진 크기에 민감하다. 앱이 긴 변 2000px로 줄여 보낸 T3 5장은 모두 한 줄 안팎이 통째로 빠졌고,
# 3000px도 T3_3·T3_5에서 빠졌다. 4000px로 키우면 대부분 살아나지만 T3_4는 오히려 빠졌다(크기 하나로는 안전하지 않음).
# 그래서 받은 크기 + 긴 변 3000 + 4000(받은 것보다 클 때만 키움, 줄이지 않음)으로 읽고 글자(공백 제외)가 가장 많은 결과를 쓴다.
# 같으면 작은 크기를 쓴다. 측정은 server/ocr_size_check.py.
READ_SIDES = (3000, 4000)


def read_sides(long_side):
    """읽을 긴 변 목록: 받은 크기 먼저, 그다음 그보다 큰 READ_SIDES."""
    return [long_side] + [s for s in READ_SIDES if s > long_side]


def _scaled(img, side):
    L = max(img.size)
    if side == L:
        return img
    s = side / L
    return img.resize((round(img.width * s), round(img.height * s)), Image.BICUBIC)


class KoHandOCR:
    def __init__(self, device: str = "gpu"):
        t = time.time()
        from huggingface_hub import snapshot_download
        rec_dir = Path(snapshot_download(REPO, revision=REVISION, allow_patterns=["rec/*"])) / "rec"
        from paddleocr import PaddleOCR
        self.ocr = PaddleOCR(
            text_detection_model_name="PP-OCRv5_mobile_det",
            text_recognition_model_name="PP-OCRv5_server_rec",
            text_recognition_model_dir=str(rec_dir),
            use_doc_orientation_classify=False, use_doc_unwarping=False, use_textline_orientation=False,
            text_rec_score_thresh=REC_SCORE_THRESH, device=device)
        _rm_empty_paddle_dir()
        self.quant = "fp32"
        self.load_sec = round(time.time() - t, 2)

    def _boxes(self, img: Image.Image):
        bgr = np.ascontiguousarray(np.asarray(img)[:, :, ::-1])   # PaddleOCR은 numpy 입력을 BGR로 본다
        r = self.ocr.predict(bgr)[0]
        return [(t, [float(v) for v in b], float(s)) for t, b, s in zip(r["rec_texts"], r["rec_boxes"], r["rec_scores"])]

    def _read(self, image, kind):
        t0 = time.time()
        name = getattr(image, "name", None) or (str(image) if not isinstance(image, Image.Image) else None)
        res = {"kind": kind, "image": Path(name).name if name else None, "status": "ok", "text": "", "lines": [],
               "sec": 0.0, "attempts": []}
        try:
            img = load_image(image)
        except Exception as e:
            res.update(status="error", error={"code": "BAD_IMAGE", "message": ERRORS["BAD_IMAGE"], "detail": str(e)})
            return res
        tries = []
        for side in read_sides(max(img.size)):
            t1 = time.time()
            items = self._boxes(_scaled(img, side))
            ls, info = arrange(items)
            chars = sum(len(_nows(x)) for x in ls)
            tries.append((ls, {"engine": "kohand", "side": side, "boxes": len(items), **info, "chars": chars,
                               "sec": round(time.time() - t1, 2)}))
        best = max(range(len(tries)), key=lambda i: (tries[i][1]["chars"], -i))   # 같으면 앞(작은 크기)
        lines = tries[best][0]
        # 고른 것을 attempts[0]에 둔다(eval_ocr_t3.py 등 예전 도구가 attempts[0]을 읽음). 나머지는 읽은 순서대로
        res["attempts"] = [{**a, "picked": i == best} for i, (_, a) in sorted(enumerate(tries), key=lambda x: x[0] != best)]
        res["read_side"] = tries[best][1]["side"]
        res["sec"] = round(time.time() - t0, 2)
        if not lines:
            res.update(status="error", error={"code": "EMPTY", "message": ERRORS["EMPTY"]})
            return res
        res["lines"] = lines
        # 종이의 줄바꿈은 문단이 아니라 줄 끝이므로 공백으로 잇는다(ocr_service.py와 같음).
        res["text"] = " ".join(lines)
        return res

    def read_topic(self, image):
        return self._read(image, "topic")

    def read_answer(self, image):
        return self._read(image, "answer")


def build_result(answer: dict, topic: dict | None = None, topic_text: str | None = None, answer_id: str | None = None) -> dict:
    """평가 LLM에 넘길 JSON. 키 구조는 ocr/page/ocr_service.py build_result와 같고 ocr.engine·note만 다르다."""
    now = datetime.now(timezone(timedelta(hours=9)))
    if topic is not None:
        t = {"text": topic["text"], "source": "photo_ocr"}
    else:
        t = {"text": topic_text or "", "source": "typed"}
    parts = [p for p in (topic, answer) if p is not None]
    errors = [{"kind": p["kind"], **p["error"]} for p in parts if p["status"] != "ok"]
    return {
        "schema": VERSION,
        "answer_id": answer_id or now.strftime("ans_%Y%m%d_%H%M%S"),
        "mode": "seodang_photo",
        "status": "ok" if not errors else "error",
        "errors": errors,
        "topic": t,
        "text": answer["text"],
        "sec": {"topic": topic["sec"] if topic else 0.0, "answer": answer["sec"],
                "total": round((topic["sec"] if topic else 0.0) + answer["sec"], 2)},
        "ocr": {
            "engine": ENGINE,
            "topic": {k: topic[k] for k in ("image", "lines", "attempts")} if topic else None,
            "answer": {k: answer[k] for k in ("image", "lines", "attempts", "read_side") if k in answer},  # read_side: 고른 긴 변(12-14 추가)
            "note": "확인·수정 화면에서 학생이 고친 뒤 평가 LLM에 넘긴다. 맞춤법은 고치지 않지만, "
                    "애매한 글씨는 바른 글자로 읽는 경우가 있음(T3 시험에서 틀린 곳 20개 중 2개).",
        },
        "created_at": now.isoformat(timespec="seconds"),
    }
