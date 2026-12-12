"""모델 호출부(교체 가능). params.yaml 모델.backend 로 고른다.

공통 인터페이스
  chat(messages, tools, *, persona, history, gen) -> {"content": str, "tool_calls": [{"id", "name", "arguments": dict}]}
      messages: 모델에 보낼 대화(OpenAI 꼴: system/user/assistant/tool). tools: 도구 명세 목록.
      history: 내부 대화 기록(목업만 씀). persona: 지금 말하는 스승(목업만 씀). gen: 이번만 바꿀 {"temperature", "seed"}.
  complete(prompt, *, temperature, seed) -> str
      한 번 묻고 답 받기(도식 정답지 생성처럼 대화와 분리된 전용 호출). 구성 스승 노트북의 llm(prompt, temperature=, seed=) 과 같은 꼴.

백엔드
  mock    규칙 기반 목업(hunjang.mock_policy). GPU·인터넷 없이 흐름 전체를 시험한다.
  ollama  Ollama (노트북·PC의 A.X 4.0 Light). 모델.ollama.template:
            ollama  /api/chat + Modelfile TEMPLATE
            hf      학습 때와 같은 HF chat template 으로 프롬프트를 만들어 /api/generate(raw)로 보낸다(transformers 필요).
                    vLLM(bf16)과 같은 입력을 받게 해서 4비트에서 생기는 차이를 양자화 탓만 남긴다.
  openai  OpenAI 호환 서버(4090의 vLLM + LoRA 어댑터)
tool_mode
  native    서버의 tools 기능을 쓴다(vLLM은 --enable-auto-tool-choice --tool-call-parser hermes 필요)
  prompted  도구 설명을 시스템 프롬프트에 넣고 <tool_call>{...}</tool_call> 을 읽는다(A.X/Qwen 계열의 Hermes 꼴)
"""
import itertools
import json
import re
import time
import urllib.request

_ids = itertools.count(1)


def _call_id():
    return f"call_{next(_ids):05d}"


def _post(url, body, headers=None, timeout=600):
    req = urllib.request.Request(url, data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                                 headers={"Content-Type": "application/json", **(headers or {})})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))


# ---------------- prompted 도구 호출(Hermes 꼴) ----------------
TOOL_CALL_RE = re.compile(r"<tool_call>\s*(\{.*?\})\s*</tool_call>", re.S)


def tools_prompt(tools):
    lines = ["", "[도구] 필요하면 아래 도구를 부른다. 부를 때는 말 끝에 다음 꼴을 그대로 쓴다(여러 개 가능):",
             '<tool_call>{"name": "도구이름", "arguments": {...}}</tool_call>',
             "도구 결과는 <tool_response> 로 돌아온다. 도구를 부르지 않으면 학생에게 하는 말만 쓴다.", "<tools>"]
    for t in tools:
        lines.append(json.dumps(t["function"], ensure_ascii=False))
    lines.append("</tools>")
    return "\n".join(lines)


def parse_prompted(text):
    calls = []
    for m in TOOL_CALL_RE.finditer(text or ""):
        try:
            d = json.loads(m.group(1))
            args = d.get("arguments") or d.get("parameters") or {}
            if isinstance(args, str):
                args = json.loads(args or "{}")
            calls.append({"id": _call_id(), "name": d["name"], "arguments": args})
        except Exception:  # noqa: BLE001
            continue
    content = TOOL_CALL_RE.sub("", text or "").strip()
    return {"content": content, "tool_calls": calls}


def to_prompted_messages(messages, tools):
    out = []
    for m in messages:
        if m["role"] == "system":
            out.append({"role": "system", "content": m["content"] + tools_prompt(tools)})
        elif m["role"] == "assistant":
            txt = m.get("content") or ""
            for c in m.get("tool_calls") or []:
                txt += "\n<tool_call>" + json.dumps({"name": c["name"], "arguments": c["arguments"]}, ensure_ascii=False) + "</tool_call>"
            out.append({"role": "assistant", "content": txt.strip()})
        elif m["role"] == "tool":
            out.append({"role": "user", "content": f"<tool_response>\n{m['content']}\n</tool_response>"})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


def hf_messages(messages):
    """학습 데이터(make_sft_data.to_hf)와 같은 꼴."""
    out = []
    for m in messages:
        if m["role"] == "assistant":
            d = {"role": "assistant", "content": m.get("content") or ""}
            if m.get("tool_calls"):
                d["tool_calls"] = [{"type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in m["tool_calls"]]
            out.append(d)
        elif m["role"] == "tool":
            out.append({"role": "tool", "name": m.get("name"), "content": m["content"]})
        else:
            out.append({"role": m["role"], "content": m["content"]})
    return out


class BaseLLM:
    name = "base"
    model = None

    def __init__(self, params):
        self.params = params
        self.tool_mode = params["모델"].get("tool_mode", "native")
        g = params["모델"].get("생성", {})
        self.temperature, self.max_tokens, self.seed = g.get("temperature", 0.3), g.get("max_tokens", 700), g.get("seed", 7)
        self.last_latency_ms = None


class MockLLM(BaseLLM):
    name = "mock"
    model = "mock-policy"

    def chat(self, messages, tools, *, persona="hunjang", history=None, gen=None):
        from .mock_policy import decide
        t0 = time.time()
        out = decide(history or messages, persona, [t["function"]["name"] for t in tools])
        for c in out.get("tool_calls", []):
            c.setdefault("id", _call_id())
        self.last_latency_ms = int((time.time() - t0) * 1000)
        return out

    def complete(self, prompt, *, temperature=0.0, seed=0):
        from .mock_policy import mock_answer_key_json
        return mock_answer_key_json(prompt)


class OllamaLLM(BaseLLM):
    name = "ollama"

    def __init__(self, params):
        super().__init__(params)
        c = params["모델"]["ollama"]
        self.url, self.model, self.num_ctx = c["url"].rstrip("/"), c["model"], c.get("num_ctx", 8192)
        self.template, self.tokenizer, self.extra = c.get("template", "ollama"), c.get("tokenizer", "skt/A.X-4.0-Light"), c.get("options") or {}
        self._tok = None

    def _opts(self, temperature=None, seed=None, num_predict=None, **_):
        return {"temperature": self.temperature if temperature is None else temperature, "seed": self.seed if seed is None else seed,
                "num_ctx": self.num_ctx, "num_predict": num_predict or self.max_tokens, **self.extra}

    def _hf_chat(self, messages, tools, gen):
        if self._tok is None:
            from transformers import AutoTokenizer
            self._tok = AutoTokenizer.from_pretrained(self.tokenizer)
        prompt = self._tok.apply_chat_template(hf_messages(messages), tools=tools, tokenize=False, add_generation_prompt=True)
        r = _post(f"{self.url}/api/generate", {"model": self.model, "prompt": prompt, "raw": True, "stream": False, "keep_alive": "30m",
                                               "options": dict(self._opts(**gen), stop=["<|im_end|>"])})
        return parse_prompted(r.get("response", ""))

    def chat(self, messages, tools, *, persona="hunjang", history=None, gen=None):
        t0, gen = time.time(), gen or {}
        if self.template == "hf":
            out = self._hf_chat(messages, tools, gen)
        elif self.tool_mode == "prompted":
            r = _post(f"{self.url}/api/chat", {"model": self.model, "stream": False, "keep_alive": "30m", "options": self._opts(**gen),
                                               "messages": to_prompted_messages(messages, tools)})
            out = parse_prompted(r["message"].get("content", ""))
        else:
            msgs = []
            for m in messages:
                if m["role"] == "assistant":
                    msgs.append({"role": "assistant", "content": m.get("content") or "",
                                 "tool_calls": [{"function": {"name": c["name"], "arguments": c["arguments"]}} for c in m.get("tool_calls") or []]})
                elif m["role"] == "tool":
                    msgs.append({"role": "tool", "content": m["content"], "tool_name": m.get("name")})
                else:
                    msgs.append({"role": m["role"], "content": m["content"]})
            r = _post(f"{self.url}/api/chat", {"model": self.model, "stream": False, "keep_alive": "30m", "options": self._opts(**gen),
                                               "messages": msgs, "tools": tools})
            msg = r["message"]
            calls = [{"id": _call_id(), "name": c["function"]["name"], "arguments": c["function"].get("arguments") or {}}
                     for c in msg.get("tool_calls") or []]
            out = {"content": (msg.get("content") or "").strip(), "tool_calls": calls}
            if not calls and "<tool_call>" in out["content"]:   # 템플릿이 tools를 몰라 글로 쓴 경우도 읽어 준다
                out = parse_prompted(out["content"])
        self.last_latency_ms = int((time.time() - t0) * 1000)
        return out

    def complete(self, prompt, *, temperature=0.0, seed=0):
        r = _post(f"{self.url}/api/chat", {"model": self.model, "stream": False, "format": "json", "keep_alive": "30m",
                                           "options": self._opts(temperature, seed, 1500),
                                           "messages": [{"role": "user", "content": prompt}]})
        return r["message"]["content"]


class OpenAICompatLLM(BaseLLM):
    name = "openai"

    def __init__(self, params):
        super().__init__(params)
        c = params["모델"]["openai"]
        self.url, self.model, self.key = c["url"].rstrip("/"), c["model"], c.get("api_key", "EMPTY")

    def _chat(self, body):
        return _post(f"{self.url}/chat/completions", body, {"Authorization": f"Bearer {self.key}"})

    def chat(self, messages, tools, *, persona="hunjang", history=None, gen=None):
        t0 = time.time()
        base = {"model": self.model, "temperature": self.temperature, "max_tokens": self.max_tokens, "seed": self.seed, **(gen or {})}
        if self.tool_mode == "prompted":
            r = self._chat(dict(base, messages=to_prompted_messages(messages, tools)))
            out = parse_prompted(r["choices"][0]["message"].get("content") or "")
        else:
            msgs = []
            for m in messages:
                if m["role"] == "assistant":
                    d = {"role": "assistant", "content": m.get("content") or ""}
                    if m.get("tool_calls"):
                        d["tool_calls"] = [{"id": c["id"], "type": "function",
                                            "function": {"name": c["name"], "arguments": json.dumps(c["arguments"], ensure_ascii=False)}}
                                           for c in m["tool_calls"]]
                    msgs.append(d)
                elif m["role"] == "tool":
                    msgs.append({"role": "tool", "tool_call_id": m["tool_call_id"], "content": m["content"]})
                else:
                    msgs.append({"role": m["role"], "content": m["content"]})
            r = self._chat(dict(base, messages=msgs, tools=tools, tool_choice="auto"))
            msg = r["choices"][0]["message"]
            calls = []
            for c in msg.get("tool_calls") or []:
                a = c["function"].get("arguments") or "{}"
                try:
                    a = json.loads(a) if isinstance(a, str) else a
                except json.JSONDecodeError:
                    a = {"_raw": a}
                calls.append({"id": c.get("id") or _call_id(), "name": c["function"]["name"], "arguments": a})
            out = {"content": (msg.get("content") or "").strip(), "tool_calls": calls}
            if not calls and "<tool_call>" in out["content"]:
                out = parse_prompted(out["content"])
        self.last_latency_ms = int((time.time() - t0) * 1000)
        return out

    def complete(self, prompt, *, temperature=0.0, seed=0):
        r = self._chat({"model": self.model, "temperature": temperature, "seed": seed, "max_tokens": 1500,
                        "response_format": {"type": "json_object"}, "messages": [{"role": "user", "content": prompt}]})
        return r["choices"][0]["message"]["content"]


def make_llm(params):
    b = params["모델"]["backend"]
    cls = {"mock": MockLLM, "ollama": OllamaLLM, "openai": OpenAICompatLLM}.get(b)
    if cls is None:
        raise ValueError(f"알 수 없는 모델.backend: {b} (mock | ollama | openai)")
    return cls(params)
