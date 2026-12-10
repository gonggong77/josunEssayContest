"""학습 데이터 만들기에서 Claude를 부르는 작은 도우미(연습 글 짓기, 대사 다듬기).

키·모델은 도식 정답지와 같은 설정을 쓴다(params.yaml 도식정답지.model, 키_환경변수 → 환경 변수 또는 저장소 루트 .env).
응답은 JSON 스키마로 받는다.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hunjang import config, diagram_key  # noqa: E402


class Claude:
    def __init__(self, params, effort="low", max_tokens=8000):
        import anthropic
        c = diagram_key.settings(params)
        key = config.env(c["키_환경변수"])
        if not key:
            raise SystemExit(f"멈춤: {c['키_환경변수']} 가 없습니다(환경 변수 또는 저장소 루트 .env)")
        self.client = anthropic.Anthropic(api_key=key, timeout=180.0, max_retries=3)
        self.model, self.effort, self.max_tokens = c["model"], effort, max_tokens

    def ask_json(self, system, user, schema):
        resp = self.client.messages.create(
            model=self.model, max_tokens=self.max_tokens,
            system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
            messages=[{"role": "user", "content": user}],
            output_config={"effort": self.effort, "format": {"type": "json_schema", "schema": schema}})
        if resp.stop_reason in ("refusal", "max_tokens"):
            raise RuntimeError(f"Claude 응답이 끝까지 오지 않았다: {resp.stop_reason}")
        return json.loads(next(b.text for b in resp.content if b.type == "text"))
