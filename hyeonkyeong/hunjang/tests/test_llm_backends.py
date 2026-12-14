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


def test_service_overrides_file(tmp_path, monkeypatch):
    """HUNJANG_OVERRIDES: 판은 그대로, 서버 값만 얹는다(12/12 4090 bf16 서빙)."""
    from hunjang import config
    f = tmp_path / "over.yaml"
    f.write_text("모델.openai.url: http://127.0.0.1:8002/v1\n평가.엔진: direct545\n", encoding="utf-8")
    monkeypatch.setenv("HUNJANG_OVERRIDES", str(f))
    p = config.load_params(overrides={"평가.엔진": "pipeline_v7"})
    assert p["모델"]["openai"]["url"] == "http://127.0.0.1:8002/v1"
    assert p["평가"]["엔진"] == "pipeline_v7"            # 코드에서 준 값이 위
    assert p["_service_overrides"] == {"file": "over.yaml", "keys": ["모델.openai.url", "평가.엔진"]}
    monkeypatch.delenv("HUNJANG_OVERRIDES")
    assert "_service_overrides" not in config.load_params()


def test_prompt_falls_back_to_repo_when_pan_lacks_it(tmp_path, monkeypatch):
    """판(prompts에 *_v5만)에 없는 도식 정답지 프롬프트는 저장소 prompts/에서 읽는다(12/12)."""
    from hunjang import config
    pan = tmp_path / "champion"
    (pan / "prompts").mkdir(parents=True)
    (pan / "prompts" / "hunjang_v5.txt").write_text("판 프롬프트", encoding="utf-8")
    (pan / "params.yaml").write_text((config.ROOT / "params.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    try:
        config.load_params(pan / "params.yaml")
        assert config.load_prompt("hunjang", "v5") == "판 프롬프트"
        assert config.prompt_path("diagram_key", "v1") == config.ROOT / "prompts" / "diagram_key_v1.txt"
        assert config.load_prompt("diagram_key", "v1")
    finally:
        monkeypatch.setattr(config, "PROMPTS", config.ROOT / "prompts")
