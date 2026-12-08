"""조선논술대전 한국어 도구 MCP 서버 (stdio).
평가 LLM과 훈장님 에이전트가 같이 쓴다.

도구
  spellcheck(text)            바른 AI 맞춤법 검사 (tools/spellcheck.py 재사용)
  dict_lookup(word, num)      한국어기초사전 뜻풀이 (전체를 내려받은 로컬 캐시 tools/krdict_cache.json 에서 검색)

키는 환경변수 또는 C:\\josunContest\\.env 에서 읽는다(SPELLCHECK_API_KEY, DICTIONARY_API_KEY). 코드·로그에 적지 않는다.
실행:  python tools/korean_mcp.py
"""
import json, os, re, sys, urllib.parse, urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
# MCP 클라이언트는 자식 프로세스에 최소 환경변수만 넘겨 SSL_CERT_FILE이 빠진다(conda 파이썬은 인증서를 못 찾음).
if not os.environ.get("SSL_CERT_FILE"):
    for _p in (os.path.join(sys.prefix, "Library", "ssl", "cacert.pem"),):
        if os.path.exists(_p): os.environ["SSL_CERT_FILE"] = _p
    else:
        try:
            import certifi; os.environ.setdefault("SSL_CERT_FILE", certifi.where())
        except ImportError: pass
import spellcheck as sc
from mcp.server.mcpserver import MCPServer

mcp = MCPServer("korean-tools")


def _env(name):
    v = os.environ.get(name)
    if v: return v
    p = os.path.join(os.path.dirname(HERE), ".env")
    if os.path.exists(p):
        for line in open(p, encoding="utf8"):
            m = re.match(rf"\s*{name}\s*=\s*(.*)", line)
            if m: return m.group(1).strip().strip("\"'")
    return None


@mcp.tool()
def spellcheck(text: str) -> dict:
    """한국어 글의 맞춤법·띄어쓰기·문법을 바른 AI로 검사한다.
    반환: ok, errors[{origin, revised, category, 이유, 규정, sentence}], error_sentences(오류가 있는 문장 수),
    total_sentences, notes. ok=false면 API 실패이니 검사 결과를 믿지 말 것.
    무료 플랜은 월 20,000어절을 평가 LLM과 같이 쓰므로 필요한 글에만 호출한다."""
    r = sc.check(text)
    if not r["ok"]:
        return r
    per, unmapped, total = sc.mark_sentences(text, r["errors"])
    for k, es in per.items():
        for e in es: e["sentence"] = k
    r["error_sentences"] = len(per)
    r["total_sentences"] = total
    return r


# ---- 한국어기초사전 (문화공공데이터광장 API_SOP_027) ----
# 이 API는 검색어 조건이 없고 전체 목록(약 5만 3천 건)만 쪽 단위로 준다. 한 번 내려받아 로컬 캐시에서 검색한다.
# 출처 표시(저작자표시): 국립국어원 한국어기초사전. 명세: https://www.culture.go.kr/data/openapi/openapiView.do?id=632
KR_URL = "https://api.kcisa.kr/openapi/API_SOP_027/request"
CACHE = os.path.join(HERE, "krdict_cache.json")
_entries = None


def _fetch_page(key, page, rows=1000):
    q = urllib.parse.urlencode({"serviceKey": key, "numOfRows": rows, "pageNo": page})
    req = urllib.request.Request(KR_URL + "?" + q, headers={"Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        body = json.loads(r.read().decode("utf8"))["response"]["body"]
    items = (body.get("items") or {}).get("item") or []
    return body, ([items] if isinstance(items, dict) else items)


def build_cache():
    """전체 내려받기(약 54회 호출). 반환: 항목 수."""
    key = _env("DICTIONARY_API_KEY")
    if not key: raise RuntimeError("DICTIONARY_API_KEY 없음")
    out, page = [], 1
    while True:
        body, items = _fetch_page(key, page)
        out += [{"w": i.get("title") or "", "alt": i.get("alternativeTitle") or "",
                 "d": re.sub(r"<[^>]+>", "", i.get("description") or "").replace("&apos;", "'").strip(),
                 "u": i.get("url") or ""} for i in items]
        if not items or len(out) >= int(body.get("totalCount") or 0): break
        page += 1
    with open(CACHE, "w", encoding="utf8") as f: json.dump(out, f, ensure_ascii=False)
    return len(out)


def _load():
    global _entries
    if _entries is None:
        if not os.path.exists(CACHE): build_cache()
        _entries = json.load(open(CACHE, encoding="utf8"))
    return _entries


def _norm(s):
    return s.replace("-", "").replace(" ", "")


@mcp.tool()
def dict_lookup(word: str, num: int = 10) -> dict:
    """한국어기초사전에서 낱말의 뜻풀이를 찾는다. 반환: items[{word, form(부제: 어미·접사 표기), definition, url}].
    일치하는 낱말을 먼저, 없으면 그 글자로 시작하는 낱말, 그다음 포함하는 낱말을 준다. 동형이의어는 여러 건이 나온다.
    사전에 없는 낱말(고유명사·신조어)은 items가 비어 있다. 출처: 국립국어원 한국어기초사전."""
    try:
        w, num = _norm(word.strip()), max(1, min(num, 30))
        if not w: return {"ok": False, "error": "빈 낱말"}
        es = _load()
        exact = [e for e in es if _norm(e["w"]) == w or _norm(e["alt"]) == w]
        pre = [e for e in es if e not in exact and _norm(e["w"]).startswith(w)] if len(exact) < num else []
        got = (exact + pre)[:num]
        if not got and len(w) >= 2:
            got = [e for e in es if w in _norm(e["w"])][:num]
        kind = "exact" if exact else ("prefix" if pre else ("contains" if got else "none"))
        return {"ok": True, "match": kind, "items": [{"word": e["w"], "form": e["alt"], "definition": e["d"], "url": e["u"]} for e in got]}
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {e}"}


if __name__ == "__main__":
    mcp.run()
