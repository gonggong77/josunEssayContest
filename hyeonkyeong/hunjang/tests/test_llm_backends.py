"""실제 모델 서버 대신 가짜 Ollama/OpenAI 서버를 띄워, 모델 호출부(메시지 변환·도구 호출 읽기)를 확인한다."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from hunjang import config
from hunjang.service import Runtime

SEEN = []


class Fake(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        SEEN.append((self.path, body))
        msgs = body["messages"]
        n_tool = sum(1 for m in msgs if m["role"] == "tool" or (m["role"] == "user" and "<tool_response>" in (m.get("content") or "")))
        prompted = "tools" not in body
        if n_tool == 0:
            text = "어서 오게."
            calls = [{"name": "diagnose", "arguments": {}}]
        else:
            text, calls = "계획을 받았네. 차근차근 해 보세.", []
        if self.path.startswith("/api/chat"):
            if prompted:
                msg = {"role": "assistant", "content": text + "".join(f"\n<tool_call>{json.dumps(c, ensure_ascii=False)}</tool_call>" for c in calls)}
            else:
                msg = {"role": "assistant", "content": text, "tool_calls": [{"function": c} for c in calls]}
            out = {"message": msg}
        else:
            m = {"role": "assistant", "content": text}
            if calls and not prompted:
                m["tool_calls"] = [{"id": "x1", "type": "function", "function": {"name": c["name"], "arguments": json.dumps(c["arguments"])}} for c in calls]
            elif calls:
                m["content"] += "".join(f"<tool_call>{json.dumps(c)}</tool_call>" for c in calls)
            out = {"choices": [{"message": m}]}
        data = json.dumps(out, ensure_ascii=False).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture(scope="module")
def server():
    s = HTTPServer(("127.0.0.1", 0), Fake)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{s.server_port}"
    s.shutdown()


@pytest.mark.parametrize("backend,mode", [("ollama", "native"), ("ollama", "prompted"), ("openai", "native"), ("openai", "prompted")])
def test_backend_roundtrip(server, backend, mode):
    SEEN.clear()
    p = config.load_params(overrides={"모델.backend": backend, "모델.tool_mode": mode, "모델.ollama.url": server, "모델.ollama.template": "ollama",
                                      "모델.openai.url": server + "/v1"})
    rt = Runtime(p, db_path=":memory:")
    ev = json.load(open(config.EXAMPLE_EVAL, encoding="utf-8"))
    sub = rt.submit("x", "seodang", "typed", ev["논제"], "글", ev)
    r = rt.start(sub["submission_id"])
    assert [m["text"] for m in r["messages"]] == ["어서 오게.", "계획을 받았네. 차근차근 해 보세."]
    assert r["lesson_plan"]["mode"] == "required"           # 모델이 부른 diagnose 가 실제로 실행되었다
    second = SEEN[1][1]
    roles = [m["role"] for m in second["messages"]]
    if mode == "native":
        assert roles[-1] == "tool" and "tools" in second
    else:
        assert "tools" not in second and "<tool_response>" in second["messages"][-1]["content"]
        assert "<tools>" in second["messages"][0]["content"]
