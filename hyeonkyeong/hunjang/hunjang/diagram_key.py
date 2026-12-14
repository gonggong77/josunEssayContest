"""도식 정답지 만들기: 훈장님이 Claude(Sonnet)에게 시킨다.

make_answer_key(topic, sentences, params) -> (정답지, meta)
  1. 프롬프트(prompts/diagram_key_{판}.txt + 코드의 템플릿 규칙)와 답안(문장 번호 + 문장)을 보낸다.
  2. 구조화 출력(JSON 스키마)으로 받고 diagram_templates.validate_answer_key 로 검사한다.
  3. 규칙에 어긋나면 문제 목록을 돌려주고 고쳐 내게 한다(최대시도까지). 끝내 실패하면 DiagramKeyGenError.

backend (params.yaml 도식정답지.backend, 환경 변수 HUNJANG_DIAGRAM_BACKEND 가 우선)
  claude  Claude API (키: 저장소 루트 .env 의 CLAUDE_API_KEY)
  mock    규칙 기반 목업(인터넷 없이 시험용. 답안을 주장·논증형으로 단순 배치)
  auto    훈장님 모델이 mock 이거나 키가 없으면 mock, 아니면 claude
"""
import json
import os
import time

from . import config
from . import diagram_templates as dt

FALLBACK_BETA = "server-side-fallback-2026-07-01"


class DiagramKeyGenError(RuntimeError):
    def __init__(self, message, problems=None, meta=None):
        super().__init__(message)
        self.problems = list(problems or [])
        self.meta = meta or {}


def settings(params):
    c = dict(params.get("도식정답지") or {})
    c.setdefault("backend", "auto")
    c.setdefault("model", "claude-sonnet-5-5")
    c.setdefault("effort", "medium")
    c.setdefault("max_tokens", 16000)
    c.setdefault("최대시도", 3)
    c.setdefault("프롬프트", "v1")
    c.setdefault("키_환경변수", "CLAUDE_API_KEY")
    c.setdefault("fallbacks", "default")
    c.setdefault("timeout_s", 180)
    return c


def resolve_backend(params):
    c = settings(params)
    b = os.environ.get("HUNJANG_DIAGRAM_BACKEND") or c["backend"]
    if b == "auto":
        if params["모델"]["backend"] == "mock" or not config.env(c["키_환경변수"]):
            return "mock"
        return "claude"
    if b not in ("claude", "mock"):
        raise ValueError(f"알 수 없는 도식정답지.backend: {b} (claude | mock | auto)")
    return b


# ---------------- 프롬프트 ----------------
def system_prompt(version="v1"):
    return config.load_prompt("diagram_key", version).replace("{TEMPLATES}", dt.template_prompt_block())


def user_message(topic, sentences):
    lines = ["[논제]", (topic or "(없음)").strip(), "", "[학생 답안] 문장마다 [번호]를 붙였다."]
    lines += [f"[{i}] {t}" for i, t in sentences]
    lines += ["", "위 답안의 도식 정답지를 만들어라."]
    return "\n".join(lines)


def _usable(sentences):
    return [(i, t.strip()) for i, t in sentences if isinstance(t, str) and t.strip() and t.strip() != "…"]


# ---------------- Claude ----------------
class ClaudeKeyMaker:
    name = "claude"

    def __init__(self, c):
        import anthropic   # 목업으로만 돌릴 때는 SDK가 없어도 되게 여기서 부른다
        self.anthropic = anthropic
        key = config.env(c["키_환경변수"])
        if not key:
            raise DiagramKeyGenError(f"{c['키_환경변수']} 가 없다(환경 변수 또는 저장소 루트 .env)")
        self.c = c
        self.client = anthropic.Anthropic(api_key=key, timeout=float(c["timeout_s"]), max_retries=2)

    def ask(self, system, messages):
        c = self.c
        kw = {"model": c["model"], "max_tokens": int(c["max_tokens"]),
              "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
              "messages": messages,
              "output_config": {"effort": c["effort"], "format": {"type": "json_schema", "schema": dt.response_schema()}}}
        a = self.anthropic
        try:
            if c.get("fallbacks"):
                resp = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks=c["fallbacks"], **kw)
            else:
                resp = self.client.messages.create(**kw)
        except a.AuthenticationError as e:
            raise DiagramKeyGenError(f"Claude API 키가 맞지 않다: {e.message}") from e
        except a.PermissionDeniedError as e:
            raise DiagramKeyGenError(f"Claude API 권한이 없다: {e.message}") from e
        except a.NotFoundError as e:
            raise DiagramKeyGenError(f"모델 {c['model']} 을(를) 찾지 못했다: {e.message}") from e
        except a.RateLimitError as e:
            raise DiagramKeyGenError("Claude API 사용 한도에 걸렸다. 잠시 뒤 다시 시도한다") from e
        except a.BadRequestError as e:
            raise DiagramKeyGenError(f"Claude API 요청 오류: {e.message}") from e
        except a.APIStatusError as e:
            raise DiagramKeyGenError(f"Claude API 오류({e.status_code}): {e.message}") from e
        except a.APIConnectionError as e:
            raise DiagramKeyGenError(f"Claude API에 연결하지 못했다: {e}") from e
        meta = {"model": resp.model, "stop_reason": resp.stop_reason, "request_id": getattr(resp, "_request_id", None),
                "usage": {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens,
                          "cache_read": getattr(resp.usage, "cache_read_input_tokens", None) or 0,
                          "cache_write": getattr(resp.usage, "cache_creation_input_tokens", None) or 0}}
        if resp.stop_reason == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise DiagramKeyGenError(f"모델이 정답지 작성을 거절했다(분류: {cat})", meta=meta)
        if resp.stop_reason == "max_tokens":
            raise DiagramKeyGenError("응답이 max_tokens 에서 잘렸다(도식정답지.max_tokens 를 늘린다)", meta=meta)
        text = next((b.text for b in resp.content if b.type == "text"), "")
        return text, resp.content, meta


# ---------------- 목업 ----------------
STANCE_HINTS = ("생각", "해야", "한다", "찬성", "반대", "필요")
CONCLUSION_HEADS = ("따라서", "그러므로", "결론적으로", "이처럼", "결국")
OBJECTION_HINTS = ("어떤 사람", "누군가는", "반대하는 사람", "라고 한다", "다고 한다")
RESPONSE_HEADS = ("하지만", "그러나", "그렇지만")


def mock_raw_key(sentences):
    """주장·논증형으로 단순 배치한 정답지(raw). 흐름 시험용일 뿐, 진짜 판정이 아니다."""
    ss = _usable(sentences)
    if len(ss) < 2:
        return {"type": dt.UNDECIDABLE, "type_reason": "문장이 너무 적어 구조를 찾을 수 없음", "relation": dt.NO_RELATION,
                "nodes": [], "outside": [{"text": t, "sentences": [i]} for i, t in ss]}
    nodes, seen = [], set()

    def add(role, i, t, to=()):
        base = t.rstrip(".?! ") or t
        t2, k = base, 2
        while t2 in seen:          # 글귀는 서로 달라야 한다
            t2, k = f"{base} ({k})", k + 1
        seen.add(t2)
        nid = f"n{len(nodes) + 1}"
        nodes.append({"id": nid, "role": role, "text": t2, "missing": False, "sentences": [i], "to": list(to), "tag": ""})
        return nid

    stance_idx = next((k for k, (_, t) in enumerate(ss) if not t.endswith("?") and any(h in t for h in STANCE_HINTS)), None)
    if stance_idx is None:
        stance_idx = next((k for k, (_, t) in enumerate(ss) if not t.endswith("?")), 0)
    last = len(ss) - 1
    concl_idx = last if last != stance_idx and ss[last][1].startswith(CONCLUSION_HEADS) else None
    for i, t in ss[:stance_idx]:
        if t.endswith("?"):
            add("background", i, t)
    stance = add("stance", *ss[stance_idx])
    pending_obj = None
    for k in range(len(ss)):
        if k == concl_idx or k == stance_idx or (k < stance_idx and ss[k][1].endswith("?")):
            continue
        i, t = ss[k]
        if any(h in t for h in OBJECTION_HINTS):
            pending_obj = add("objection", i, t)
        elif pending_obj and t.startswith(RESPONSE_HEADS):
            add("response", i, t, [pending_obj])
            pending_obj = None
        else:
            add("reason", i, t, [stance])
    if not any(n["role"] == "reason" for n in nodes):
        return {"type": dt.UNDECIDABLE, "type_reason": "입장을 뒷받침하는 근거 문장을 찾지 못함", "relation": dt.NO_RELATION,
                "nodes": [], "outside": [{"text": t, "sentences": [i]} for i, t in ss]}
    if concl_idx is not None:
        add("conclusion", *ss[concl_idx])
    else:
        nodes.append({"id": f"n{len(nodes) + 1}", "role": "conclusion", "text": "", "missing": True, "sentences": [], "to": [], "tag": ""})
    return {"type": "argument", "type_reason": "(목업) 입장과 근거로 단순 배치", "relation": dt.NO_RELATION,
            "nodes": nodes, "outside": []}


# ---------------- 진입점 ----------------
UNDECIDABLE_MIN = 3   # 이 문장 수 이상이면 판정 불가를 한 번 되묻는다(프롬프트 v4의 '두 문장 이하'와 같은 기준. v3의 5는 골든 G12 4문장 글을 막았다)


def make_answer_key(topic, sentences, params, maker=None):
    """반환 (정답지, meta). 정답지 type 이 undecidable 이어도 정상 반환한다(구성 스승 수업은 못 함)."""
    c = settings(params)
    ss = _usable(sentences)
    n = max((i for i, _ in ss), default=0)
    backend = maker.name if maker else resolve_backend(params)
    t0 = time.time()
    if backend == "mock":
        key = dt.validate_answer_key(mock_raw_key(ss), n_sentences=n, topic=topic)
        return key, {"backend": "mock", "model": None, "tries": 1, "notes": [], "latency_ms": int((time.time() - t0) * 1000)}

    maker = maker or ClaudeKeyMaker(c)
    system = system_prompt(c["프롬프트"])
    messages = [{"role": "user", "content": user_message(topic, ss)}]
    meta = {"backend": "claude", "model": c["model"], "prompt_version": c["프롬프트"], "tries": 0, "notes": [], "calls": []}
    problems = []
    for attempt in range(1, int(c["최대시도"]) + 1):
        meta["tries"] = attempt
        text, content, m = maker.ask(system, messages)
        meta["calls"].append(m)
        try:
            raw = json.loads(text)
            key = dt.validate_answer_key(raw, n_sentences=n, topic=topic)
            # 12/15 골든 B G14: 10문장 일화 글을 '논증 구조가 없다'며 판정 불가로 냈다. 문장이 넉넉하면 한 번은 되묻는다
            if (key["type"] == dt.UNDECIDABLE and len(ss) >= UNDECIDABLE_MIN and attempt < int(c["최대시도"])
                    and not any(x.get("undecidable_retry") for x in meta["notes"])):
                meta["notes"].append({"try": attempt, "undecidable_retry": True, "type_reason": key.get("type_reason")})
                messages = messages + [
                    {"role": "assistant", "content": content},
                    {"role": "user", "content": f"이 답안은 {len(ss)}문장이고 문장들이 이어져 있어 짜임을 읽을 수 있다. undecidable 로 두지 말고 "
                                                "6유형 가운데 가장 가까운 유형을 골라 정답지 전체를 다시 내라. 경험담 중심이면 깨달은 점을 특성으로 "
                                                "삼는 요약·설명형이나, 경험에서 끌어낸 생각을 입장으로 삼는 주장·논증형으로 놓는다. "
                                                "논제에 답했는지는 따지지 않는다. 답안에 없는 내용을 지어내지 않는다."}]
                continue
            meta["latency_ms"] = int((time.time() - t0) * 1000)
            return key, meta
        except json.JSONDecodeError as e:
            problems = [f"JSON으로 읽을 수 없다: {e}"]
        except dt.AnswerKeyError as e:
            problems = e.problems
        meta["notes"].append({"try": attempt, "problems": problems[:12]})
        messages = messages + [
            {"role": "assistant", "content": content},
            {"role": "user", "content": "정답지가 템플릿 규칙에 맞지 않는다:\n" + "\n".join(f"- {x}" for x in problems[:12])
                                        + "\n문제를 고친 정답지 전체를 다시 내라. 답안에 없는 내용을 지어내지 않는다."},
        ]
    meta["latency_ms"] = int((time.time() - t0) * 1000)
    raise DiagramKeyGenError(f"{meta['tries']}번 시도했지만 규칙에 맞는 정답지를 만들지 못했다", problems, meta)
