"""학습 데이터 만들기에서 Claude를 부르는 작은 도우미(연습 글 짓기, 대사 다듬기).
Claude: API로 부른다. FileClaude: 요청을 파일로 뽑고 다른 Claude 세션이 쓴 답 파일을 읽는다(API 비용 없음).

키·모델은 도식 정답지와 같은 설정을 쓴다(params.yaml 도식정답지.model, 키_환경변수 → 환경 변수 또는 저장소 루트 .env).
응답은 JSON 스키마로 받는다.
"""
import hashlib
import json
import re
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


class Pending(BaseException):
    """파일 모드에서 아직 답이 없는 요청. 이 대화는 여기서 멈추고 다음 차례에 처음부터 다시 돈다(씨앗이 같아 똑같이 흘러간다)."""


class FileClaude:
    """API 대신 파일로 주고받는다. 답이 있으면 돌려주고, 없으면 요청을 모아 두고 Pending 을 던진다.
    work/requests/*.md 를 다른 Claude가 읽고 work/answers/<같은 이름>.json 에 답을 쓴다."""

    def __init__(self, work, kinds):
        self.work, self.kinds, self.pending = Path(work), kinds, {}   # kinds: {system: (이름, 한 파일 건수, 답 예)}
        self.answers = {}
        for p in sorted((self.work / "answers").glob("*.json")):
            self.answers.update(json.loads(p.read_text(encoding="utf-8-sig")))

    def ask_json(self, system, user, schema):
        # 요청 id 는 내용으로 정한다. 도구 결과의 무작위 id(g_0b1ee43b 등)는 빼서 다시 돌려도 같은 id 가 나오게 한다
        key = hashlib.sha1((system + re.sub(r"[0-9a-f]{8,}", "", user)).encode()).hexdigest()[:12]
        got = self.answers.get(key)
        if isinstance(got, dict) and all(k in got for k in schema["required"]):
            return got
        self.pending[key] = (system, user)
        raise Pending(key)

    def write_requests(self):
        req = self.work / "requests"
        req.mkdir(parents=True, exist_ok=True)
        (self.work / "answers").mkdir(exist_ok=True)
        for p in req.glob("*.md"):
            p.unlink()
        files = 0
        for system, (name, size, example) in self.kinds.items():
            keys = sorted(k for k, v in self.pending.items() if v[0] == system)
            for i in range(0, len(keys), size):
                part = keys[i:i + size]
                stem = f"{name}_{part[0]}"
                body = [f"# 요청 {stem} ({len(part)}건)",
                        f"아래 [지시]를 지켜 요청마다 답한다. 답은 answers/{stem}.json 파일 하나에 JSON 으로만 쓴다(요청 id → 답):",
                        "```json", json.dumps({k: example for k in part[:2]}, ensure_ascii=False), "```",
                        "모든 요청 id에 답한다. 요청끼리 섞지 않는다. 다듬기의 줄 id는 기록의 [다듬을 줄 m_…] 에 적힌 것을 쓴다.", "", "## 지시", system]
                body += [f"\n## 요청 id: {k}\n{self.pending[k][1]}" for k in part]
                (req / f"{stem}.md").write_text("\n".join(body), encoding="utf-8")
                files += 1
        return files
