"""12/14 앱 QA 재현 시험의 공통 도구: 실제 평가 JSON(서버 sub_000034~041)으로 세션을 열고,
목업 모델 대신 실제 모델(LoRA)이 앱 시험에서 한 말을 그대로 내게 해 서버 규칙이 막는지 본다."""
import json
from pathlib import Path

from hunjang import config
from hunjang.llm import MockLLM, _call_id
from hunjang.service import Runtime

DATA = Path(__file__).parent / "data"
P = config.load_params(overrides={"모델.backend": "mock"})


def eval_of(sub):
    return json.loads((DATA / f"qa_1214_{sub}.json").read_text(encoding="utf-8"))["eval_json"]


class ScriptLLM(MockLLM):
    """목업 모델과 같되, 조건(when(history, persona))이 맞으면 정해 둔 말(실제 모델이 한 말)을 낸다."""

    def __init__(self, params, rules=()):
        super().__init__(params)
        self.rules = list(rules)
        self.calls = []

    def chat(self, messages, tools, *, persona="hunjang", history=None, gen=None):
        h = history or messages
        for when, reply in self.rules:
            if when(h, persona):
                out = reply(h) if callable(reply) else reply
                out = {"content": out.get("content", ""),
                       "tool_calls": [dict(c, id=c.get("id") or _call_id()) for c in out.get("tool_calls", [])]}
                self.calls.append(("script", persona))
                self.last_latency_ms = 0
                return out
        self.calls.append(("mock", persona))
        return super().chat(messages, tools, persona=persona, history=history, gen=gen)


def last_user(h):
    return next((m["content"] for m in reversed(h) if m["role"] == "user"), "")


def call(name, **args):
    return {"name": name, "arguments": args}


def open_session(sub, rules=(), student="stu_fix_20261214_hunjang"):
    rt = Runtime(P, db_path=":memory:")
    rt.llm = ScriptLLM(P, rules)
    ev = eval_of(sub)
    s = rt.submit(student, "seodang", "typed", ev["논제"], ev["답안"]["text"], ev)
    r = rt.start(s["submission_id"])
    return rt, r["session_id"], r


def texts(r, speaker=None):
    return [m["text"] for m in r["messages"] if m["speaker"] != "student" and (speaker is None or m["speaker"] == speaker)]
