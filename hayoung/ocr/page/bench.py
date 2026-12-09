"""사진 → 텍스트 후보 모델 비교(CER·속도·GPU 메모리, bf16 vs 4비트).

python bench.py --model axvl|qwen3vl8|varco --quant bf16|nf4 [--sets t1,t2,t3w,t4] [--limit N]
→ results/<model>_<quant>.jsonl(항목별) + results/<model>_<quant>.summary.json

지표(정답·출력 모두 같은 정규화):
- cer_line: 줄마다 앞뒤 공백 지우고 연속 공백 1개, 빈 줄 뺌, '\n'으로 이음 → 줄바꿈·띄어쓰기까지 포함한 CER
- cer_nows: 모든 공백·줄바꿈을 지운 CER(글자 인식만)
- len_ratio: 출력 글자 수/정답 글자 수(공백 제외). 1보다 많이 크면 지어냄·반복, 작으면 빠뜨림
양자화(nf4): bitsandbytes 4비트 nf4 + 이중 양자화, 계산 bf16. 비전 인코더·프로젝터·lm_head는 bf16 유지.
"""
import argparse, json, re, time
from pathlib import Path

import torch
from PIL import Image

ROOT = Path(__file__).resolve().parent
DATA = ROOT / "data"
PROMPTS = {
    # p0: 1차 비교(12.09 오전)에 쓴 지시
    "p0": ("이 사진에 적힌 글을 보이는 그대로 옮겨 적어 주세요. "
           "맞춤법이나 띄어쓰기가 틀려도 고치지 말고, 줄바꿈은 사진 속 줄과 똑같이 하세요. "
           "설명이나 다른 말 없이 적힌 글만 출력하세요."),
    # p1: 목적 + 예시(예시 낱말은 T3·T5 오류와 겹치지 않게 고름) + LaTeX 금지
    "p1": ("이 사진은 학생이 쓴 글입니다. 맞춤법 채점에 쓰이므로 틀린 글자도 그대로 남겨야 합니다.\n"
           "1. 종이에 쓰인 글자를 한 글자씩 보이는 그대로 옮기세요. 맞춤법이나 띄어쓰기가 틀려도 절대 고치지 마세요.\n"
           "   예: '할께요'는 '할께요'로, '설겆이'는 '설겆이'로, '희안하다'는 '희안하다'로, '어의없다'는 '어의없다'로, '할수있다'는 '할수있다'로 적습니다.\n"
           "2. 줄바꿈은 사진 속 줄과 같게 하세요.\n"
           "3. 숫자와 문장 부호는 보이는 그대로 적고, 수식 기호(LaTeX)는 쓰지 마세요.\n"
           "4. 설명이나 다른 말 없이 적힌 글만 출력하세요."),
    # p2: 예시만 짧게
    "p2": ("사진 속 글을 보이는 그대로 옮겨 적으세요. 틀린 맞춤법과 띄어쓰기도 고치지 말고 쓰인 대로 적으세요 "
           "(예: '할께요'→'할께요', '설겆이'→'설겆이', '희안하다'→'희안하다'). "
           "수식 기호는 쓰지 말고, 설명 없이 글만 출력하세요."),
}
PROMPT = PROMPTS["p0"]
GEN_EXTRA = {}  # main()에서 --nrng 등으로 채움(생성 설정 비교용)
# 4비트에서 뺄 모듈(비전 인코더·프로젝터·lm_head). transformers 5.x는 이름 앞부분 정규식(re.match),
# 4.x는 부분 문자열로 맞추므로 두 형식을 다 넣는다.
SKIP = ["model.visual", "vision_tower", "multi_modal_projector", "lm_head",
        r".*\.visual", r".*vision_tower", r".*multi_modal_projector", r".*lm_head"]
REPOS = {"axvl": "skt/A.X-4.0-VL-Light", "qwen3vl8": "Qwen/Qwen3-VL-8B-Instruct", "varco": "NCSOFT/VARCO-VISION-2.0-1.7B-OCR", "easyocr": "easyocr ko+en"}


# ---------------- 지표 ----------------
def norm_line(s):
    lines = [re.sub(r"[ \t　]+", " ", l).strip() for l in s.replace("\r", "").split("\n")]
    return "\n".join(l for l in lines if l)


def norm_nows(s):
    return re.sub(r"\s+", "", s)


def lev(a, b):
    if len(a) < len(b):
        a, b = b, a
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def score(ref, hyp):
    r1, h1 = norm_line(ref), norm_line(hyp)
    r2, h2 = norm_nows(ref), norm_nows(hyp)
    return {"cer_line": lev(r1, h1) / max(1, len(r1)), "cer_nows": lev(r2, h2) / max(1, len(r2)),
            "len_ratio": len(h2) / max(1, len(r2)), "ref_chars": len(r2)}


# ---------------- 모델 ----------------
def bnb(quant):
    if quant == "bf16":
        return {}
    from transformers import BitsAndBytesConfig
    return {"quantization_config": BitsAndBytesConfig(
        load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=torch.bfloat16, llm_int8_skip_modules=SKIP)}


def resize_long(img, long_side, upscale=False):
    w, h = img.size
    s = long_side / max(w, h)
    if s < 1 or upscale:
        img = img.resize((max(1, round(w * s)), max(1, round(h * s))), Image.BICUBIC)
    return img


class Qwen3VL:
    long_side = 2048

    def __init__(self, repo, quant):
        from transformers import AutoProcessor, Qwen3VLForConditionalGeneration
        self.proc = AutoProcessor.from_pretrained(repo)
        self.model = Qwen3VLForConditionalGeneration.from_pretrained(repo, dtype=torch.bfloat16, device_map="cuda", **bnb(quant)).eval()

    def read(self, img, max_new):
        img = resize_long(img, self.long_side)
        msgs = [{"role": "user", "content": [{"type": "image", "image": img}, {"type": "text", "text": PROMPT}]}]
        inp = self.proc.apply_chat_template(msgs, tokenize=True, add_generation_prompt=True, return_dict=True, return_tensors="pt").to("cuda")
        out = self.model.generate(**inp, max_new_tokens=max_new, do_sample=False)
        ids = out[0][inp["input_ids"].shape[1]:]
        return self.proc.decode(ids, skip_special_tokens=True), len(ids), inp["input_ids"].shape[1]


class AXVL:
    long_side = 2048

    def __init__(self, repo, quant):
        from transformers import AutoModelForCausalLM, AutoProcessor
        self.proc = AutoProcessor.from_pretrained(repo, trust_remote_code=True)
        self.model = AutoModelForCausalLM.from_pretrained(repo, trust_remote_code=True, torch_dtype=torch.bfloat16, device_map="cuda", **bnb(quant)).eval()

    def read(self, img, max_new):
        img = resize_long(img, self.long_side)
        msgs = [{"role": "user", "content": [{"type": "image"}, {"type": "text", "text": PROMPT}]}]
        text = self.proc.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        inp = self.proc(images=[img], text=[text], padding=True, return_tensors="pt").to("cuda")
        # 저장소 generation_config가 use_cache=False라 토큰마다 전체를 다시 계산함(64토큰 17초) → 켬
        out = self.model.generate(**inp, max_new_tokens=max_new, do_sample=False, use_cache=True, **GEN_EXTRA)
        ids = out[0][inp["input_ids"].shape[1]:]
        return self.proc.decode(ids, skip_special_tokens=True), len(ids), inp["input_ids"].shape[1]


class Varco:
    """VARCO OCR 전용: 프롬프트 '<ocr>' → <char>글자</char><bbox>x1,y1,x2,y2</bbox> 나열. bbox로 줄을 다시 묶는다.
    모델 카드 권장대로 긴 변 2304 미만이면 2304로 키운다."""
    long_side = 2304
    token_mult = 4  # 단어마다 bbox를 내므로 출력 토큰이 약 4배

    def __init__(self, repo, quant):
        from transformers import AutoProcessor, LlavaOnevisionForConditionalGeneration
        self.proc = AutoProcessor.from_pretrained(repo)
        self.model = LlavaOnevisionForConditionalGeneration.from_pretrained(repo, dtype=torch.bfloat16, attn_implementation="sdpa", device_map="cuda", **bnb(quant)).eval()

    def read(self, img, max_new):
        img = resize_long(img, self.long_side, upscale=True)
        msgs = [{"role": "user", "content": [{"type": "image", "image": img}, {"type": "text", "text": "<ocr>"}]}]
        inp = self.proc.apply_chat_template(msgs, add_generation_prompt=True, tokenize=True, return_dict=True, return_tensors="pt").to("cuda", torch.bfloat16)
        out = self.model.generate(**inp, max_new_tokens=max_new, do_sample=False)
        ids = out[0][inp["input_ids"].shape[1]:]
        raw = self.proc.decode(ids, skip_special_tokens=False)
        return self.to_text(raw), len(ids), inp["input_ids"].shape[1], raw

    @staticmethod
    def to_text(raw):
        items = []
        for t, b in re.findall(r"<char>(.*?)</char>\s*<bbox>(.*?)</bbox>", raw, re.S):
            nums = [float(x) for x in re.findall(r"[-\d.]+", b)]
            if len(nums) >= 4:
                items.append((t, nums[:4]))
        if not items:  # 형식이 다르면 태그만 지운 글
            return re.sub(r"<[^>]+>", " ", raw)
        items.sort(key=lambda it: (it[1][1] + it[1][3]) / 2)
        lines = []
        for t, (x1, y1, x2, y2) in items:
            yc, hh = (y1 + y2) / 2, (y2 - y1)
            if lines and abs(yc - lines[-1]["yc"]) < 0.5 * max(hh, lines[-1]["h"]):
                lines[-1]["w"].append((x1, t))
            else:
                lines.append({"yc": yc, "h": hh, "w": [(x1, t)]})
        return "\n".join(" ".join(t for _, t in sorted(l["w"])) for l in lines)


def boxes_to_lines(items):
    """[(글, (x1,y1,x2,y2))] → 세로 중심이 가까운 것끼리 한 줄, 줄 안은 왼쪽부터."""
    items = sorted(items, key=lambda it: (it[1][1] + it[1][3]) / 2)
    lines = []
    for t, (x1, y1, x2, y2) in items:
        yc, hh = (y1 + y2) / 2, (y2 - y1)
        if lines and abs(yc - lines[-1]["yc"]) < 0.5 * max(hh, lines[-1]["h"]):
            lines[-1]["w"].append((x1, t))
        else:
            lines.append({"yc": yc, "h": hh, "w": [(x1, t)]})
    return "\n".join(" ".join(t for _, t in sorted(l["w"])) for l in lines)


class EasyOCR:
    """기준선(원고지 때 쓴 것). 양자화 없음, quant 인자는 무시."""
    long_side = 2048

    def __init__(self, repo, quant):
        import easyocr
        self.r = easyocr.Reader(["ko", "en"], gpu=True)

    def read(self, img, max_new):
        import numpy as np
        res = self.r.readtext(np.array(resize_long(img, self.long_side)))
        items = [(t, (min(p[0] for p in b), min(p[1] for p in b), max(p[0] for p in b), max(p[1] for p in b))) for b, t, _ in res]
        return boxes_to_lines(items), 0, 0


# transformers 4.x는 저장소 이름의 '.'(A.X-4.0) 때문에 원격 코드를 못 불러온다 → 점 없는 로컬 링크가 있으면 그걸 씀
LOCAL = {"axvl": ROOT / "models" / "ax4vl_light"}

MODELS = {"axvl": AXVL, "qwen3vl8": Qwen3VL, "varco": Varco, "easyocr": EasyOCR}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", required=True, choices=MODELS)
    ap.add_argument("--quant", default="bf16", choices=["bf16", "nf4"])
    ap.add_argument("--sets", default="t1,t2,t3w,t4")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--tag", default="")
    ap.add_argument("--prompt", default="p0", choices=list(PROMPTS))
    ap.add_argument("--nrng", type=int, default=0, help="no_repeat_ngram_size(0=끔): 같은 토큰 n개 묶음 반복 금지")
    a = ap.parse_args()
    global PROMPT
    PROMPT = PROMPTS[a.prompt]
    if a.nrng:
        GEN_EXTRA["no_repeat_ngram_size"] = a.nrng
    name = f"{a.model}_{a.quant}{a.tag}"
    (ROOT / "results").mkdir(exist_ok=True)

    torch.cuda.reset_peak_memory_stats()
    t0 = time.time()
    src = str(LOCAL[a.model]) if a.model in LOCAL and LOCAL[a.model].exists() else REPOS[a.model]
    m = MODELS[a.model](src, a.quant)
    load_s, load_mem = time.time() - t0, torch.cuda.max_memory_allocated() / 2**30
    print(f"[{name}] loaded {load_s:.0f}s, {load_mem:.2f} GiB", flush=True)

    summary = {"model": a.model, "repo": REPOS[a.model], "quant": a.quant, "prompt": a.prompt, "gen_extra": GEN_EXTRA, "load_gib": round(load_mem, 2), "sets": {}}
    out = open(ROOT / "results" / f"{name}.jsonl", "w", encoding="utf-8")
    for s in a.sets.split(","):
        rows = [json.loads(l) for l in open(DATA / f"{s}.jsonl", encoding="utf-8")]
        if a.limit:
            rows = rows[:a.limit]
        max_new = (256 if s == "t1" else 2048) * getattr(m, "token_mult", 1)
        acc = {"cer_line": 0, "cer_nows": 0, "err_line": 0, "err_nows": 0, "chars": 0, "sec": 0, "n": 0, "runaway": 0}
        for r in rows:
            img = Image.open(DATA / r["image"]).convert("RGB")
            torch.cuda.synchronize(); t = time.time()
            res = m.read(img, max_new)
            torch.cuda.synchronize(); dt = time.time() - t
            hyp, ntok, nin = res[:3]
            sc = score(r["text"], hyp)
            rec = {"set": s, "id": r["id"], "sec": round(dt, 2), "out_tokens": ntok, "in_tokens": nin, **{k: round(v, 4) if isinstance(v, float) else v for k, v in sc.items()},
                   "ref": r["text"], "hyp": hyp}
            if len(res) > 3:
                rec["raw"] = res[3]
            out.write(json.dumps(rec, ensure_ascii=False) + "\n"); out.flush()
            acc["n"] += 1; acc["sec"] += dt; acc["cer_line"] += sc["cer_line"]; acc["cer_nows"] += sc["cer_nows"]
            acc["err_nows"] += sc["cer_nows"] * sc["ref_chars"]; acc["chars"] += sc["ref_chars"]
            acc["runaway"] += sc["len_ratio"] > 1.3 or ntok >= max_new
        n = acc["n"]
        summary["sets"][s] = {"n": n, "cer_line_mean": round(acc["cer_line"] / n, 4), "cer_nows_mean": round(acc["cer_nows"] / n, 4),
                              "cer_nows_micro": round(acc["err_nows"] / max(1, acc["chars"]), 4), "sec_mean": round(acc["sec"] / n, 2),
                              "runaway": acc["runaway"]}
        print(f"[{name}] {s}: {summary['sets'][s]}", flush=True)
    summary["peak_gib"] = round(torch.cuda.max_memory_allocated() / 2**30, 2)
    summary["peak_reserved_gib"] = round(torch.cuda.max_memory_reserved() / 2**30, 2)
    (ROOT / "results" / f"{name}.summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[{name}] peak {summary['peak_gib']} GiB (reserved {summary['peak_reserved_gib']})", flush=True)


if __name__ == "__main__":
    main()
