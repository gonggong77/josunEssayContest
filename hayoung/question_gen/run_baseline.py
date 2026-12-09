"""문제생성 LLM 기준선(프롬프팅만) 실행.

사용: python run_baseline.py [--model PATH_OR_ID] [--out results.jsonl] [--limit N] [--load-4bit]
대화 이력은 카테고리가 바뀌어도 한 줄로 이어 붙인다(메모리 방식 미정 — 기준선용 임시 방식).
"""
import argparse, json, re, time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer

import fake_news
from fake_news import TOOL_SPEC

search_news = fake_news.search_news  # --news policy 이면 정책브리핑으로 교체

HERE = Path(__file__).parent
SYSTEM = (HERE / "prompts" / "system.txt").read_text(encoding="utf-8")
TOOL_RE = re.compile(r"<tool_call>(.*?)</tool_call>", re.S)
LENGTH = 800  # 서당 논제 분량(과거시험과 동일)
GEN = dict(do_sample=True, temperature=0.7, top_p=0.9, max_new_tokens=1200)


def parse_json(text):
    s = re.sub(r"```(?:json)?", "", text)
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        return None
    try:
        return json.loads(s[i:j + 1])
    except json.JSONDecodeError:
        return None


class Runner:
    def __init__(self, model, load_4bit=False):
        self.tok = AutoTokenizer.from_pretrained(model)
        kw = dict(dtype=torch.bfloat16, device_map="cuda")
        if load_4bit:
            from transformers import BitsAndBytesConfig
            kw["quantization_config"] = BitsAndBytesConfig(
                load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16)
        self.model = AutoModelForCausalLM.from_pretrained(model, **kw).eval()

    @torch.no_grad()
    def generate(self, messages):
        text = self.tok.apply_chat_template(messages, tools=[TOOL_SPEC], tokenize=False,
                                            add_generation_prompt=True)
        ids = self.tok(text, return_tensors="pt").to("cuda")
        out = self.model.generate(**ids, **GEN, pad_token_id=self.tok.pad_token_id)
        new = out[0, ids["input_ids"].shape[1]:]
        s = self.tok.decode(new, skip_special_tokens=False)
        return s.split("<|im_end|>")[0].strip(), len(new)

    def turn(self, history, category, user):
        history.append({"role": "user", "content": f"[현재 카테고리: {category}]\n{user}"})
        tool_calls, raw_steps, ntok = [], [], 0
        t0 = time.time()
        for _ in range(3):  # 도구 호출 최대 2회 + 최종 답
            text, n = self.generate(history)
            ntok += n
            raw_steps.append(text)
            calls = TOOL_RE.findall(text)
            if not calls:
                history.append({"role": "assistant", "content": text})
                break
            parsed = []
            for c in calls:
                try:
                    parsed.append(json.loads(c))
                except json.JSONDecodeError:
                    parsed.append({"name": "?", "arguments": {}, "_raw": c})
            history.append({"role": "assistant", "content": "",
                            "tool_calls": [{"function": {"name": p.get("name"), "arguments": p.get("arguments", {})}}
                                           for p in parsed]})
            for p in parsed:
                args = p.get("arguments") or {}
                res = search_news(**args) if p.get("name") == "search_news" else {"error": "unknown tool"}
                tool_calls.append({"call": p, "result": res})
                history.append({"role": "tool", "content": json.dumps(res, ensure_ascii=False)})
        parsed = parse_json(raw_steps[-1])
        if isinstance(parsed, dict):
            # 고정값은 코드가 채운다: 분량 800자, 자동 전환 여부 = 최종 카테고리 != 선택 카테고리
            parsed["model_changed_flag"] = parsed.get("category_changed")
            parsed["category_changed"] = parsed.get("category") != category
            for x in parsed.get("topics") or []:
                if isinstance(x, dict):
                    x["length"] = LENGTH
        return {"final_raw": raw_steps[-1], "steps": raw_steps, "parsed": parsed,
                "tool_calls": tool_calls, "seconds": round(time.time() - t0, 2), "new_tokens": ntok}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="skt/A.X-4.0-Light")
    ap.add_argument("--out", default=str(HERE / "results.jsonl"))
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--load-4bit", action="store_true")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--news", choices=["fake", "policy"], default="fake")
    a = ap.parse_args()
    if a.news == "policy":
        global search_news
        import policy_news
        search_news = policy_news.search_news
    torch.manual_seed(a.seed)
    cases = [json.loads(l) for l in open(HERE / "devset.jsonl", encoding="utf-8")]
    if a.limit:
        cases = cases[:a.limit]
    r = Runner(a.model, a.load_4bit)
    with open(a.out, "w", encoding="utf-8") as f:
        for c in cases:
            history = [{"role": "system", "content": SYSTEM}]
            outs = []
            for tn in c["turns"]:
                o = r.turn(history, tn["category"], tn["user"])
                o.update({"category_in": tn["category"], "user": tn["user"], "expect": tn["expect"]})
                outs.append(o)
            f.write(json.dumps({"id": c["id"], "kind": c["kind"], "turns": outs}, ensure_ascii=False) + "\n")
            f.flush()
            print(c["id"], c["kind"], [o["seconds"] for o in outs], flush=True)


if __name__ == "__main__":
    main()
