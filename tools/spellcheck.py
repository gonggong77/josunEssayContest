"""바른 AI 맞춤법 검사 클라이언트 (평가LLM_판정기준_확정안.md 4-7).
API 문서: https://bareun.ai/docs/ko/3.5.0/howtouse/api-correct

- 청크: 답안이 CHUNK_LIMIT자를 넘으면 문장 경계(4-6 분리기)에서 나눈다.
- 오류 문장 판정: 교정 블록(nested 포함)의 범주가 COUNTED 중 하나이고, 블록 위치가 그 문장 안이면 오류 문장.
- 키는 환경변수 BAREUN_API_KEY 또는 .env의 SPELLCHECK_API_KEY. 코드에 적지 않는다.
- 미확인: OpenSession 요청 필드(명세에 없음, config를 싣는 것은 추정). 실패하면 세션 없이 보낸다.
"""
import json, os, re, sys, urllib.request, urllib.error
sys.path.insert(0, os.path.dirname(__file__))
from split_sentences import split_sentences

BASE = "https://api.bareun.ai/bareun.RevisionService/"
CHUNK_LIMIT = 500   # 사용자가 알려 준 값. 문서(클라우드)는 5,000자. 확인되면 바꾼다.
MARKER = re.compile(r"[\(\[][가-힣A-Za-z]{1,2}[\)\]]")
COUNTED = {"GRAMMER", "WORD", "SPACING", "STANDARD", "TYPO", "FOREIGN_WORD", "CONFUSABLE_WORDS", "SENTENCE"}
# CONFIRM(확인 필요), THINKING, UNKNOWN은 오류로 세지 않는다.
CONFIG = {
    "disable_caret_spacing": True,          # 전문용어 붙여 쓴 것(인공지능)을 오류로 보지 않는다
    "disable_vx_spacing": True,             # 보조 용언 붙여 쓰기 허용 범위를 오류로 보지 않는다
    "disable_single_quote_correction": True, # ‘개’와 ‘이’ 같은 작은따옴표 용어를 고치지 않는다
    "enable_sentence_check": True,          # 주술·목술 호응, 성분 생략, 번역투 피동
    # 기본값 유지: contested_fix=false, public_term_refine=false, bias_check 확인 블록(본문 안 바뀜)
}

def sentence_spans(text):
    """4-6 분리기로 나눈 문장의 (시작, 끝) 위치. 못 찾으면 None."""
    spans, cur = [], 0
    for s in split_sentences(text):
        i = text.find(s, cur)
        if i < 0:
            spans.append(None); continue
        spans.append((i, i + len(s))); cur = i + len(s)
    return spans

def make_chunks(text, limit=CHUNK_LIMIT):
    """[(시작 위치, 청크 글)]. 문장 경계에서 나누고, 문장 하나가 limit보다 길면 공백에서 나눈다."""
    if len(text) <= limit:
        return [(0, text)]
    pieces = []  # (start, end) 문장 또는 조각
    for sp in sentence_spans(text):
        if sp is None: continue
        a, b = sp
        while b - a > limit:  # 한 문장이 너무 길면 공백에서 자른다
            cut = text.rfind(" ", a, a + limit)
            cut = cut if cut > a else a + limit
            pieces.append((a, cut)); a = cut + 1 if text[cut:cut+1] == " " else cut
        pieces.append((a, b))
    chunks, start, end = [], None, None
    for a, b in pieces:
        if start is None: start, end = a, b
        elif b - start <= limit: end = b
        else:
            chunks.append((start, text[start:end])); start, end = a, b
    if start is not None: chunks.append((start, text[start:end]))
    return chunks

def _span(o):
    if isinstance(o, dict):
        c = o.get("content", ""); return o.get("begin_offset", o.get("beginOffset", 0)), c
    return None, str(o)

def collect_errors(resp, chunk_start=0):
    """응답에서 오류 블록 목록. 병합 블록(Merged)은 nested를 대신 쓴다."""
    helps = resp.get("helps", {})
    out = []
    def walk(b):
        nested = b.get("nested") or []
        if nested:
            for n in nested: walk(n)
            return
        revs = b.get("revisions") or []
        if not revs: return
        r = revs[0]; cat = r.get("category", "UNKNOWN")
        if cat not in COUNTED: return
        off, content = _span(b.get("origin"))
        if MARKER.search(content): return   # 제시문 기호((다)는 → (다)은 같은 오탐)는 세지 않는다. 호출 전에 정한 전처리.
        h = helps.get(r.get("help_id") or r.get("helpId") or "", {})
        out.append({"offset": None if off is None else chunk_start + off, "origin": content,
                    "revised": b.get("revised"), "category": cat,
                    "이유": h.get("comment", ""), "규정": h.get("ruleArticle", h.get("rule_article", ""))})
    for b in resp.get("revised_blocks", resp.get("revisedBlocks", [])): walk(b)
    return out

def mark_sentences(text, errors):
    """오류를 문장 번호에 붙인다. 위치를 모르거나 문장 밖이면 'unmapped'."""
    spans = sentence_spans(text)
    per, unmapped = {}, []
    for e in errors:
        k = None
        if e["offset"] is not None:
            for i, sp in enumerate(spans):
                if sp and sp[0] <= e["offset"] < sp[1]: k = i; break
        if k is None: unmapped.append(e)
        else: per.setdefault(k, []).append(e)
    return per, unmapped, len(spans)

# ---- 네트워크 (키 필요, 시험하지 않음) ----
def _key():
    k = os.environ.get("BAREUN_API_KEY") or os.environ.get("SPELLCHECK_API_KEY")
    if not k:
        p = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
        if os.path.exists(p):
            for line in open(p, encoding="utf8"):
                m = re.match(r"\s*SPELLCHECK_API_KEY\s*=\s*(.*)", line)
                if m: k = m.group(1).strip().strip('"\'')
    if not k: raise RuntimeError("API 키 없음")
    return k

def _post(method, body, timeout=20):
    req = urllib.request.Request(BASE + method, data=json.dumps(body).encode("utf8"),
                                 headers={"api-key": _key(), "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r: return json.loads(r.read().decode("utf8"))

def check(text, limit=CHUNK_LIMIT):
    """답안 전체를 청크로 나눠 검사. 반환: {'ok':bool, 'errors':[...], 'notes':[...]} (실패 시 ok=False, 호출자가 LLM만으로 채점)."""
    notes, errors, sid = [], [], None
    try:
        chunks = make_chunks(text, limit)
        if len(chunks) > 1:
            try: sid = _post("OpenSession", {"config": CONFIG}).get("sessionId") or None
            except Exception as e: notes.append(f"세션 열기 실패(세션 없이 진행): {type(e).__name__}")
        for start, c in chunks:
            body = {"document": {"content": c, "language": "ko_KR"}, "encoding_type": "UTF32", "config": CONFIG}
            if sid: body["sessionId"] = sid
            resp = _post("CorrectError", body)
            tr = resp.get("truncation")
            if tr: raise RuntimeError(f"앞부분만 처리됨: {tr.get('processed_chars', tr.get('processedChars'))}자")
            errors += collect_errors(resp, start)
        return {"ok": True, "errors": errors, "notes": notes, "chunks": len(chunks)}
    except Exception as e:
        return {"ok": False, "errors": [], "notes": notes + [f"맞춤법 API 실패: {type(e).__name__}: {e}"], "chunks": 0}
    finally:
        if sid:
            try: _post("CloseSession", {"sessionId": sid})
            except Exception: pass
