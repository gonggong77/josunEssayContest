"""사진 → 텍스트 OCR 기능 (서당 "밖에서 쓴 글" 경로: 논제 사진·답안 사진 → 평가 LLM 입력 JSON).

모델: A.X 4.0 VL Light 4비트(nf4, 2026-12-09 사용자 확정). 실행 환경은 .venv_tf4(transformers 4.53 + flash-attn).
설정 근거는 PLAN.md 2장(1차 후보 비교)·3장(프롬프트·반복 억제 비교).

사용 예
    from ocr_service import PhotoOCR, build_result
    ocr = PhotoOCR()                                  # 모델 한 번만 올림(4060에서는 평가 LLM과 차례로)
    topic = ocr.read_topic("topic.jpg")               # 인쇄 논제 사진
    answer = ocr.read_answer("answer.jpg")            # 손글씨 답안 사진
    result = build_result(answer, topic=topic)        # 평가 LLM에 넘길 JSON(dict)
    ocr.unload()                                      # GPU 비우기

명령줄
    python ocr_service.py --answer a.jpg [--topic t.jpg | --topic-text "논제"] [--out result.json]

폭주(같은 말 반복·토큰 한도 도달·비정상적으로 긴 출력)가 생기면 설정을 바꿔 한 번 다시 읽고,
그래도 폭주면 status="error", error.code="RUNAWAY"로 알린다(앱은 다시 찍기 안내).
"""
import argparse, json, re, sys, time
from datetime import datetime, timezone, timedelta
from pathlib import Path

import torch
from PIL import Image, ImageOps

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT / "models" / "ax4vl_light"   # 점 없는 이름 링크(transformers 4.x 원격 코드 제약)
MODEL_NAME = "skt/A.X-4.0-VL-Light"
VERSION = "photo_ocr/0.1"

# 12.09 비교(PLAN.md 3장)에서 고른 지시: bench.py의 p2. 예시 낱말은 시험셋 오류와 겹치지 않게 고름.
ANSWER_PROMPT = (
    "사진 속 글을 보이는 그대로 옮겨 적으세요. 틀린 맞춤법과 띄어쓰기도 고치지 말고 쓰인 대로 적으세요 "
    "(예: '할께요'→'할께요', '설겆이'→'설겆이', '희안하다'→'희안하다'). "
    "수식 기호는 쓰지 말고, 설명 없이 글만 출력하세요.")
TOPIC_PROMPT = (
    "이 사진에 인쇄된 논술 문제(제시문과 논제)를 보이는 그대로 옮겨 적으세요. "
    "줄바꿈은 사진 속 줄과 같게 하고, 수식 기호(LaTeX)는 쓰지 말고, 설명 없이 글만 출력하세요.")

# 첫 시도와 폭주 시 다시 읽기 설정
FIRST = {"long_side": 2048, "no_repeat_ngram_size": 15}   # 15토큰 묶음 반복 금지: 원고지 사진 폭주 615%→6.5%
RETRY = {"long_side": 1600, "no_repeat_ngram_size": 10}
MAX_NEW_TOKENS = 2048
MAX_CHARS = 4000          # 답안 한 장이 이보다 길면 폭주로 봄(원고지 2장 분량의 약 5배)

SKIP = ["vision_tower", "multi_modal_projector", "lm_head", r".*vision_tower", r".*multi_modal_projector", r".*lm_head"]
ERRORS = {
    "RUNAWAY": "글자를 제대로 읽지 못했어요. 종이 전체가 잘 보이게, 그림자 없이 다시 찍어 주세요.",
    "EMPTY": "사진에서 글자를 찾지 못했어요. 글이 쓰인 종이를 다시 찍어 주세요.",
    "BAD_IMAGE": "사진 파일을 열 수 없어요. 다른 사진을 올려 주세요.",
}


def clean(text: str) -> str:
    """모델 출력 정리: 코드 블록 표시, LaTeX 수식 표기($\\displaystyle 2$ → 2, \\cdot 반복 → …), 줄 끝 공백."""
    t = re.sub(r"^```[a-z]*\n?|```$", "", text.strip())
    t = re.sub(r"(\\cdot\s*){2,}", "…", t)
    t = re.sub(r"\$\\displaystyle\s*([^$]*?)\s*\$", r"\1", t)
    t = re.sub(r"\$([^$\n]{1,30})\$", r"\1", t)
    t = t.replace("\\cdot", "·")
    lines = [re.sub(r"[ \t]+", " ", l).strip() for l in t.split("\n")]
    return "\n".join(l for l in lines if l)


def runaway_reason(text: str, n_tokens: int) -> str | None:
    """폭주 판정. 이유 문자열 또는 None."""
    if n_tokens >= MAX_NEW_TOKENS:
        return "token_limit"
    if len(text) > MAX_CHARS:
        return "too_long"
    flat = re.sub(r"\s", "", text)
    if re.search(r"(.{2,40}?)\1{4,}", flat):   # 2~40글자 묶음이 5번 넘게 연달아 반복
        return "repeat"
    return None


def load_image(src) -> Image.Image:
    img = src if isinstance(src, Image.Image) else Image.open(src)
    img = ImageOps.exif_transpose(img)          # 휴대폰 사진의 회전 정보 반영
    return img.convert("RGB")


class PhotoOCR:
    def __init__(self, quant: str = "nf4", model_dir: Path = MODEL_DIR):
        from transformers import AutoModelForCausalLM, AutoProcessor, BitsAndBytesConfig
        t = time.time()
        q = {}
        if quant == "nf4":
            q["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
                bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=SKIP)
        self.proc = AutoProcessor.from_pretrained(str(model_dir), trust_remote_code=True)
        self.model = AutoModelForCausalLM.from_pretrained(
            str(model_dir), trust_remote_code=True, torch_dtype=torch.bfloat16, device_map="cuda", **q).eval()
        self.quant = quant
        self.load_sec = round(time.time() - t, 2)

    def unload(self):
        del self.model, self.proc
        torch.cuda.empty_cache()

    @torch.inference_mode()
    def _generate(self, img, prompt, cfg):
        w, h = img.size
        s = cfg["long_side"] / max(w, h)
        if s < 1:
            img = img.resize((round(w * s), round(h * s)), Image.BICUBIC)
        msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": prompt}]}]
        text = self.proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = self.proc(images=[img], text=[text], return_tensors="pt").to("cuda")
        extra = {"no_repeat_ngram_size": cfg["no_repeat_ngram_size"]} if cfg["no_repeat_ngram_size"] else {}
        # 저장소 generation_config가 use_cache=False라 직접 켬(13배 빠름, 결과 같음)
        out = self.model.generate(**inp, max_new_tokens=MAX_NEW_TOKENS, do_sample=False, use_cache=True, **extra)
        ids = out[0][inp["input_ids"].shape[1]:]
        return self.proc.decode(ids, skip_special_tokens=True), len(ids)

    def _read(self, image, prompt, kind):
        t0 = time.time()
        name = getattr(image, "name", None) or (str(image) if not isinstance(image, Image.Image) else None)
        res = {"kind": kind, "image": Path(name).name if name else None, "status": "ok", "text": "", "lines": [],
               "sec": 0.0, "attempts": []}
        try:
            img = load_image(image)
        except Exception as e:
            res.update(status="error", error={"code": "BAD_IMAGE", "message": ERRORS["BAD_IMAGE"], "detail": str(e)})
            return res
        for cfg in (FIRST, RETRY):
            t = time.time()
            raw, n = self._generate(img, prompt, cfg)
            text = clean(raw)
            why = runaway_reason(text, n)
            res["attempts"].append({**cfg, "tokens": n, "sec": round(time.time() - t, 2), "runaway": why})
            if why is None:
                break
        res["sec"] = round(time.time() - t0, 2)
        if why is not None:
            res.update(status="error", error={"code": "RUNAWAY", "message": ERRORS["RUNAWAY"], "detail": why})
            return res
        if not re.sub(r"\s", "", text):
            res.update(status="error", error={"code": "EMPTY", "message": ERRORS["EMPTY"]})
            return res
        res["lines"] = text.split("\n")
        # 종이의 줄바꿈은 문단이 아니라 줄 끝이므로 공백으로 잇는다(문단 정보는 사진에서 알 수 없음 → 한 문단).
        res["text"] = " ".join(res["lines"])
        return res

    def read_topic(self, image):
        return self._read(image, TOPIC_PROMPT, "topic")

    def read_answer(self, image):
        return self._read(image, ANSWER_PROMPT, "answer")


def build_result(answer: dict, topic: dict | None = None, topic_text: str | None = None, answer_id: str | None = None) -> dict:
    """평가 LLM에 넘길 JSON. 평가 입력은 topic.text + text (12.07 A 합의, docs/원고지_데이터_형식_초안.md와 같은 이름)."""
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
            "engine": f"{MODEL_NAME} nf4 / {VERSION}",
            "topic": {k: topic[k] for k in ("image", "lines", "attempts")} if topic else None,
            "answer": {k: answer[k] for k in ("image", "lines", "attempts")},
            "note": "확인·수정 화면에서 학생이 고친 뒤 평가 LLM에 넘긴다. 맞춤법 오류 일부를 모델이 바르게 고쳐 읽는 한계가 있음(PLAN.md 3장).",
        },
        "created_at": now.isoformat(timespec="seconds"),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--answer", required=True, nargs="+", help="답안 사진(여러 장이면 각각 결과 JSON)")
    ap.add_argument("--topic", help="논제 사진")
    ap.add_argument("--topic-text", help="논제를 직접 입력한 경우")
    ap.add_argument("--out", help="결과 JSON 파일(답안이 여러 장이면 폴더)")
    a = ap.parse_args()
    ocr = PhotoOCR()
    print(f"model loaded {ocr.load_sec}s, GPU {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB", file=sys.stderr)
    topic = ocr.read_topic(a.topic) if a.topic else None
    results = [build_result(ocr.read_answer(p), topic=topic, topic_text=a.topic_text, answer_id=Path(p).stem) for p in a.answer]
    print(f"GPU peak {torch.cuda.max_memory_allocated() / 2**30:.2f} GiB", file=sys.stderr)
    if a.out and len(results) > 1:
        Path(a.out).mkdir(parents=True, exist_ok=True)
        for r in results:
            (Path(a.out) / f"{r['answer_id']}.json").write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
    elif a.out:
        Path(a.out).write_text(json.dumps(results[0], ensure_ascii=False, indent=1), encoding="utf-8")
    else:
        print(json.dumps(results if len(results) > 1 else results[0], ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
