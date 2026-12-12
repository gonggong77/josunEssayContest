"""점수 근거 설명: 평가 모델이 낸 항목별 점수를 받아 Claude Sonnet이 근거 문장과 이유를 쓴다 (학습설정 8장).

explain_scores(topic, sentences, scores, text=, spell=, backend="claude"|"mock") -> (설명, meta)
  topic      논제 문자열
  sentences  [(번호, 문장)]  번호는 1부터. 앱의 문장 분리기(tools/split_sentences.py) 결과를 그대로 쓴다.
  scores     {항목코드: 0~3}  평가 모델이 낸 점수. 바꾸지 않는다.
  text       학생 글 원문(문장 분리 전). 문법 오류 위치를 문장 번호로 바꿀 때 쓴다.
  spell      바른 API 결과(grammar.spellcheck(text)). 주지 않으면 여기서 부른다(문법 항목이 있을 때만).
문법(exp_grammar)은 Claude가 설명하지 않는다. 바른 API가 찾은 오류(원문·교정·이유·규정)를 그대로 쓴다(grammar.py).
단어 사용(exp_vocab)은 Claude가 문제 낱말(word)과 더 알맞은 낱말(better)을 기본형으로 적고, 코드가 한국어기초사전
(DICTIONARY_API_KEY로 받은 캐시, vocab.py)에서 찾는다. 사전에 없으면 다시 쓰게 하고, 찾은 뜻풀이를 돌려줘
뜻풀이에 맞게 설명을 고치게 한 뒤, 화면에는 사전 뜻풀이 원문을 붙인다.
나머지 항목은 Claude Sonnet이 설명한다.
3점 항목(단어·문법 제외)은 strengths에 잘한 근거(문장 번호, 원문 인용, 3점 기준의 무엇을 충족했는지)를 1~2개 쓴다(v2).
설명 = {"items": [{"code", "name", "score", "findings": [{"sentence", "quote", "problem", ...}],
                   "strengths": [{"sentence", "quote", "good"}], "summary"}],
        "한줄평": {"표현", "구성", "내용", "전반"}}   (v2: 같은 호출에서 영역별 한줄평도 쓴다)

흐름: 프롬프트(prompts/explain_v1.txt + 루브릭.md 표) → 구조화 출력(JSON 스키마) → validate() 검사
      → 어긋나면 문제 목록을 주고 다시 쓰게 한다(최대 MAX_TRIES). 끝내 실패하면 ExplainError.
키: 환경 변수 CLAUDE_API_KEY → 저장소 루트 .env 의 CLAUDE_API_KEY → anthropic 기본 자격 증명.
"""
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))
from common import ITEMS, NAME, ROOT  # noqa: E402
from grammar import grammar_item, spellcheck  # noqa: E402
import vocab  # noqa: E402

MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
MAX_TOKENS = 16000
MAX_TRIES = 3
PROMPT_VERSION = "v2"   # v2(2026-12-10): 3점 항목에 잘한 근거(strengths), 영역별 한줄평
FALLBACK_BETA = "server-side-fallback-2026-07-01"
API_ITEMS = ("exp_grammar",)   # Claude 대신 바른 API로 설명하는 항목
AREA = {"org": "구성", "cont": "내용", "exp": "표현"}
AREA_OF = {c: AREA[g] for c, _, g, _ in ITEMS}
ONE_LINER_KEYS = ("표현", "구성", "내용", "전반")
NO_STRENGTH = ("exp_vocab",)   # 3점이어도 잘한 근거 없이 summary 한 문장만(문법은 API 쪽, 2026-12-10 사용자 결정)


class ExplainError(RuntimeError):
    def __init__(self, message, problems=None, meta=None):
        super().__init__(message)
        self.problems = list(problems or [])
        self.meta = meta or {}


# ---------------- 프롬프트 ----------------
def rubric_rows():
    """루브릭.md 표 → {이름: (세부, 3, 2, 1, 0)}"""
    rows = {}
    for line in (HERE.parent / "루브릭.md").read_text(encoding="utf-8").splitlines():
        cells = [c.strip().replace("<br>", " ") for c in line.strip().strip("|").split("|")]
        if len(cells) == 7 and cells[0] in ("표현", "구성", "내용"):
            rows[cells[1]] = tuple(cells[2:])
    return rows


def system_prompt(codes):
    rows = rubric_rows()
    blocks = []
    for c in codes:
        detail, s3, s2, s1, s0 = rows[NAME[c]]
        blocks.append(f"[{NAME[c]}]\n세부: {detail}\n3점: {s3}\n2점: {s2}\n1점: {s1}\n0점: {s0}")
    text = (HERE / "prompts" / f"explain_{PROMPT_VERSION}.txt").read_text(encoding="utf-8")
    return text.replace("{RUBRIC}", "\n\n".join(blocks))


def user_message(topic, sentences, scores, ref=None):
    lines = ["[논제]", (topic or "(없음)").strip(), "", "[학생 글] 문장마다 [번호]를 붙였다."]
    lines += [f"[{i}] {t}" for i, t in sentences]
    lines += ["", "[채점 결과]"]
    lines += [f"{c} ({NAME[c]}): {s}점" for c, s in scores.items()]
    if ref:
        lines += ["", "[참고 점수] 설명하지 않는다. 한줄평을 쓸 때만 본다."]
        lines += [f"{n} ({a}): {s}점" for n, (a, s) in ref.items()]
    lines += ["", "위 점수마다 근거를 설명하고, 영역별 한줄평을 써라."]
    return "\n".join(lines)


def response_schema(codes):
    finding = {"type": "object", "additionalProperties": False, "required": ["sentence", "quote", "problem", "word", "better"],
               "properties": {"sentence": {"type": "integer"}, "quote": {"type": "string"}, "problem": {"type": "string"},
                              "word": {"type": "string"}, "better": {"type": "string"}}}
    strength = {"type": "object", "additionalProperties": False, "required": ["sentence", "quote", "good"],
                "properties": {"sentence": {"type": "integer"}, "quote": {"type": "string"}, "good": {"type": "string"}}}
    item = {"type": "object", "additionalProperties": False, "required": ["code", "findings", "strengths", "summary"],
            "properties": {"code": {"type": "string", "enum": list(codes)},
                           "findings": {"type": "array", "items": finding},
                           "strengths": {"type": "array", "items": strength}, "summary": {"type": "string"}}}
    one = {"type": "object", "additionalProperties": False, "required": list(ONE_LINER_KEYS),
           "properties": {k: {"type": "string"} for k in ONE_LINER_KEYS}}
    return {"type": "object", "additionalProperties": False, "required": ["items", "한줄평"],
            "properties": {"items": {"type": "array", "items": item}, "한줄평": one}}


# ---------------- 검사 ----------------
def _norm(s):
    return re.sub(r"\s+", " ", s).strip()


def validate(raw, sentences, scores):
    """반환 (정리된 설명, 문제 목록). 문제가 없으면 문제 목록이 빈다."""
    probs = []
    sent = {i: _norm(t) for i, t in sentences}
    items = raw.get("items") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return None, ["items 배열이 없다"]
    seen = {}
    for it in items:
        c = it.get("code")
        if c not in scores:
            probs.append(f"요청에 없는 항목 {c}")
            continue
        if c in seen:
            probs.append(f"{c} 항목이 두 번 나왔다")
            continue
        seen[c] = it
        fs, s = it.get("findings") or [], scores[c]
        if not _norm(it.get("summary") or ""):
            probs.append(f"{c}: summary가 비었다")
        if s == 3 and fs:
            probs.append(f"{c}: 3점인데 지적이 {len(fs)}개 있다. 3점 항목은 findings를 비운다")
        if s < 3 and not 1 <= len(fs) <= 3:
            probs.append(f"{c}: {s}점이면 findings가 1~3개여야 하는데 {len(fs)}개다")
        st = it.get("strengths") or []
        want = s == 3 and c not in NO_STRENGTH
        if want and not 1 <= len(st) <= 2:
            probs.append(f"{c}: 3점이면 strengths가 1~2개여야 하는데 {len(st)}개다")
        if not want and st:
            probs.append(f"{c}: " + ("단어 사용 항목은" if c in NO_STRENGTH else f"{s}점 항목은") + " strengths를 비운다")
        for 이름, 글, 칸 in (("지적", fs, "problem"), ("잘한 점", st, "good")):
            for k, f in enumerate(글, 1):
                n, q = f.get("sentence"), f.get("quote") or ""
                if not _norm(f.get(칸) or ""):
                    probs.append(f"{c} {이름} {k}: {칸}이 비었다")
                if n == 0:
                    if q:
                        probs.append(f"{c} {이름} {k}: 문장 0번이면 quote를 비운다")
                elif n not in sent:
                    probs.append(f"{c} {이름} {k}: 문장 번호 {n}이 글에 없다")
                elif not _norm(q):
                    probs.append(f"{c} {이름} {k}: quote가 비었다")
                elif _norm(q) not in sent[n]:
                    probs.append(f"{c} {이름} {k}: quote '{q}'가 [{n}]번 문장에 글자 그대로 없다. 원문에서 그대로 옮긴다")
    for c in scores:
        if c not in seen:
            probs.append(f"{c} 항목 설명이 빠졌다")
    one = raw.get("한줄평") if isinstance(raw.get("한줄평"), dict) else {}
    for k in ONE_LINER_KEYS:
        if not _norm(str(one.get(k) or "")):
            probs.append(f"한줄평 '{k}'가 비었다")
    out = {"items": [{"code": c, "name": NAME[c], "score": scores[c], "findings": seen[c].get("findings") or [],
                      "strengths": seen[c].get("strengths") or [], "summary": seen[c].get("summary", "")} for c in scores if c in seen],
           "한줄평": {k: str(one.get(k) or "") for k in ONE_LINER_KEYS}}
    return out, probs


# ---------------- Claude ----------------
class ClaudeExplainer:
    name = "claude"

    def __init__(self):
        import anthropic
        self.a = anthropic
        key = os.environ.get("CLAUDE_API_KEY") or _dotenv("CLAUDE_API_KEY")
        self.client = anthropic.Anthropic(api_key=key, timeout=180.0, max_retries=2) if key else \
            anthropic.Anthropic(timeout=180.0, max_retries=2)

    def ask(self, system, messages, schema):
        a = self.a
        kw = {"model": MODEL, "max_tokens": MAX_TOKENS, "messages": messages,
              "system": [{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
              "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": schema}}}
        try:
            resp = self.client.beta.messages.create(betas=[FALLBACK_BETA], fallbacks="default", **kw)
        except a.AuthenticationError as e:
            raise ExplainError(f"Claude API 키가 맞지 않다: {e.message}") from e
        except a.PermissionDeniedError as e:
            raise ExplainError(f"Claude API 권한이 없다: {e.message}") from e
        except a.NotFoundError as e:
            raise ExplainError(f"모델 {MODEL} 을(를) 찾지 못했다: {e.message}") from e
        except a.RateLimitError as e:
            raise ExplainError("Claude API 사용 한도에 걸렸다. 잠시 뒤 다시 시도한다") from e
        except a.BadRequestError as e:
            raise ExplainError(f"Claude API 요청 오류: {e.message}") from e
        except a.APIStatusError as e:
            raise ExplainError(f"Claude API 오류({e.status_code}): {e.message}") from e
        except a.APIConnectionError as e:
            raise ExplainError(f"Claude API에 연결하지 못했다: {e}") from e
        meta = {"model": resp.model, "stop_reason": resp.stop_reason,
                "usage": {"input": resp.usage.input_tokens, "output": resp.usage.output_tokens,
                          "cache_read": getattr(resp.usage, "cache_read_input_tokens", None) or 0,
                          "cache_write": getattr(resp.usage, "cache_creation_input_tokens", None) or 0}}
        if resp.stop_reason == "refusal":
            cat = getattr(getattr(resp, "stop_details", None), "category", None)
            raise ExplainError(f"모델이 설명을 거절했다(분류: {cat})", meta=meta)
        if resp.stop_reason == "max_tokens":
            raise ExplainError("응답이 max_tokens 에서 잘렸다", meta=meta)
        text = next((b.text for b in resp.content if b.type == "text"), "")
        return text, resp.content, meta


def _dotenv(name):
    for p in (ROOT / ".env",):
        if not p.exists():
            continue
        for line in open(p, encoding="utf-8-sig"):
            k, sep, v = line.partition("=")
            if sep and k.strip() == name:
                return v.strip().strip('"').strip("'")
    return None


# ---------------- 목업 (인터넷 없이 흐름 시험용. 진짜 설명이 아니다) ----------------
def mock_raw(sentences, scores):
    first = next(((i, t) for i, t in sentences if t.strip()), (0, ""))
    items = []
    for c, s in scores.items():
        if s == 3:
            st = [] if c in NO_STRENGTH else [{"sentence": first[0], "quote": first[1].strip()[:10], "good": "(목업) 3점 기준을 충족해요."}]
            items.append({"code": c, "findings": [], "strengths": st, "summary": "(목업) 잘 썼어요."})
        else:
            q = first[1].strip()[:10]
            items.append({"code": c, "findings": [{"sentence": first[0], "quote": q, "problem": "(목업) 기준에 못 미쳐요.",
                                                  "word": "", "better": ""}],
                          "strengths": [], "summary": f"(목업) {s}점이에요."})
    return {"items": items, "한줄평": {k: f"(목업) {k} 한줄평입니다." for k in ONE_LINER_KEYS}}


# ---------------- 진입점 ----------------
def explain_scores(topic, sentences, scores, text=None, spell=None, backend="claude", explainer=None, extra=None):
    """extra: Claude가 설명하지 않는 다른 항목 점수 {이름: (영역, 점수)} (예: 분량). 한줄평을 쓸 때만 참고로 준다."""
    sentences = [(int(i), t) for i, t in sentences if isinstance(t, str) and t.strip()]
    scores = {c: int(s) for c, s in scores.items() if c in NAME}
    for c, s in scores.items():
        if not 0 <= s <= 3:
            raise ValueError(f"{c} 점수 {s} 가 0~3 밖이다")
    t0 = time.time()
    api = {c: s for c, s in scores.items() if c in API_ITEMS}
    llm = {c: s for c, s in scores.items() if c not in API_ITEMS}
    meta = {"backend": backend, "tries": 0, "calls": []}

    api_items = {}
    if api:
        if text is None:
            text = " ".join(t for _, t in sentences)
        if spell is None and backend != "mock":
            spell = spellcheck(text)
        api_items["exp_grammar"] = grammar_item(text, sentences, api["exp_grammar"], spell)
        meta["spell_ok"] = api_items["exp_grammar"]["api_ok"]

    ref = {NAME[c]: (AREA_OF[c], s) for c, s in api.items()}
    ref.update(extra or {})
    llm_items, 한줄평 = {}, {}
    if llm and backend == "mock":
        out, probs = validate(mock_raw(sentences, llm), sentences, llm)
        if probs:
            raise ExplainError("목업 설명 검사 실패", probs)
        llm_items = {it["code"]: it for it in out["items"]}
        한줄평 = out["한줄평"]
        meta["tries"] = 1
    elif llm:
        ex = explainer or ClaudeExplainer()
        codes = list(llm)
        system, schema = system_prompt(codes), response_schema(codes)
        messages = [{"role": "user", "content": user_message(topic, sentences, llm, ref)}]
        meta.update({"model": MODEL, "prompt_version": PROMPT_VERSION})
        probs, lookups, grounded = [], {}, "exp_vocab" not in llm
        for attempt in range(1, MAX_TRIES + 1 + (0 if grounded else 1)):   # 단어 항목이 있으면 뜻풀이 확인 한 번이 더 있다
            meta["tries"] = attempt
            text_out, content, m = ex.ask(system, messages, schema)
            meta["calls"].append(m)
            try:
                raw = json.loads(text_out)
            except json.JSONDecodeError:
                raw, probs = None, ["응답이 JSON이 아니다"]
            if raw is not None:
                out, probs = validate(raw, sentences, llm)
                if not probs:
                    probs, lookups = vocab.check_findings(out["items"], text or "")
                if not probs and (grounded or not lookups):   # 단어 지적이 없으면 확인할 것도 없다
                    vocab.attach(out["items"], lookups, text)
                    llm_items = {it["code"]: it for it in out["items"]}
                    한줄평 = out["한줄평"]
                    break
            if not probs and not grounded:   # 사전 뜻풀이를 주고 단어 설명을 다시 확인하게 한다
                grounded = True
                messages += [{"role": "assistant", "content": content},
                             {"role": "user", "content": vocab.grounding_message(lookups)}]
                continue
            messages += [{"role": "assistant", "content": content},
                         {"role": "user", "content": "다음 문제를 고쳐서 전체 설명을 다시 내라.\n" + "\n".join(f"- {p}" for p in probs)}]
        else:
            raise ExplainError(f"{meta['tries']}번 시도했지만 검사를 통과하지 못했다", probs, meta)

    meta["latency_ms"] = int((time.time() - t0) * 1000)
    items = [api_items.get(c) or llm_items[c] for c in scores]
    for it in items:
        it.setdefault("source", "claude" if backend != "mock" else "mock")
        it.setdefault("strengths", [])   # 문법(바른 API)은 잘한 근거 없이 summary만
    return {"items": items, "한줄평": 한줄평}, meta
