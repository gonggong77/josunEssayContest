"""ws6 vLLM(터널 ssh -N -L 18002:127.0.0.1:8002 ws6)의 기본 모델에 논제-글 관련 여부를 묻는 실험용 판정기. 서빙에서는 평가기.VLLM관련판정기(질문 B)를 쓴다."""
import json, math, urllib.request
URL = "http://127.0.0.1:18002/v1"
Q = """[논제]
{topic}

[학생 글]
{essay}

위 학생 글이 논제가 묻는 것에 대해 쓴 글인지 판단하라. 논제에 대해 쓴 글이면 '예', 논제와 다른 주제를 다룬 글이면 '아니오'라고만 답하라."""
def chat(u): return "<|im_start|><|user|>" + u + "<|im_end|><|im_start|><|assistant|>"
def p_yes(topic, essay, model="skt/A.X-4.0-Light"):
    body = {"model": model, "prompt": chat(Q.format(topic=topic.strip(), essay=essay)), "max_tokens": 1, "temperature": 0, "logprobs": 20}
    req = urllib.request.Request(URL + "/completions", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=120) as r:
        ch = json.loads(r.read())["choices"][0]
    top = ch["logprobs"]["top_logprobs"][0]
    y = sum(math.exp(v) for k, v in top.items() if k.strip().startswith("예"))
    n = sum(math.exp(v) for k, v in top.items() if k.strip().startswith("아"))
    return (y / (y + n) if y + n > 0 else None), top
if __name__ == "__main__":
    import glob, sys
    from pathlib import Path
    for f in sorted(glob.glob(str(Path(__file__).parent.parent / "subs/sub_*.json"))):
        d = json.load(open(f, encoding="utf-8")); p, top = p_yes(d["topic_text"], d["text"])
        print(Path(f).stem, round(p, 4), d["topic_text"][:40], sorted(top.items(), key=lambda x: -x[1])[:3] if f.endswith("48.json") else "")
