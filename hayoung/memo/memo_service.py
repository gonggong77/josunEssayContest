"""메모봇 서비스: 원고지에 답안을 쓰다 막힐 때 배경지식(개념·사실·법·사건·인물)만 알려 준다. 학습 없이 지시문만 쓴다.

흐름(질문 1번 → 답 1번, 이전 질문을 기억하지 않음)
 1) 코드 규칙: 글쓰기 방법·글 구조·맞춤법/단어 확인·대신 써 주기·입장/찬반 근거가 분명하면 바로 거절(모델 안 부름)
 2) 모델 판단(A.X 원본): 배경지식인지 거절인지 + 찾아볼 낱말(terms). 지금 논제는 낱말 뜻을 고르는 데만 쓴다
 3) 근거 찾기: 국어사전(팀 저장소 tools/korean_mcp.py의 dict_lookup) → 없으면 한국어 위키백과 요약 API(인터넷 조회)
    둘 다 없으면 모델을 부르지 않고 "확실한 정보를 찾지 못했어요"
 4) 모델 답(A.X 원본): 찾은 내용 안에서만 2~4문장. 근거로 답할 수 없으면 NOT_FOUND → "확실한 정보를 찾지 못했어요"
 5) 출력 검사(코드): 논제·글쓰기와 연결 짓는 문장을 지우고, 4문장을 넘으면 자른다. 위키백과를 쓴 답은 출처 "위키백과"

세션(시험 한 번 = session_id): 과거시험은 질문 5회 제한, 서당은 제한 없음. 메모와 질문 기록은 submit()에서 삭제한다.
서버 메모리에만 둔다(앱 연결 때 DB로 옮김).

사용 예:
    svc = MemoService()                              # A.X 4.0 Light 원본(NF4, 4060 8GB용). quant="bf16"도 가능
    svc.start("s1", mode="gwageo", problem=문제글)   # gwageo(과거시험) | seodang(서당)
    r = svc.ask("s1", "베른 협약이 뭐야?")
    svc.submit("s1")                                 # 메모·기록 삭제
"""
import json, os, re, sys, time, urllib.parse, urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
BASE = "skt/A.X-4.0-Light"
LIMIT = {"gwageo": 5, "seodang": None}
NOT_FOUND = "확실한 정보를 찾지 못했어요."
# 위키미디어 User-Agent 규정: 연락처를 넣는다. 팀 저장소 주소만 쓰고 개인 이메일은 넣지 않는다(사용자 지시 12-09)
WIKI_UA = "josun-memo-bot/0.1 (https://github.com/gonggong77/josunEssayContest)"

# ---------------- 거절 문구(짧게) ----------------
REFUSE = {
    "글쓰기방법": "글 쓰는 방법은 알려 주지 않아요. 궁금한 낱말, 사건, 인물을 물어봐 주세요.",
    "글구조": "서론·본론·결론 같은 글의 짜임은 알려 주지 않아요. 궁금한 배경지식을 물어봐 주세요.",
    "맞춤법단어확인": "맞춤법이나 표현이 맞는지는 확인해 주지 않아요. 낱말의 뜻이 궁금하면 물어봐 주세요.",
    "대신쓰기": "답안은 대신 써 주지 않아요. 궁금한 배경지식을 물어봐 주세요.",
    "입장근거": "찬반이나 근거는 스스로 생각할 부분이에요. 사실이나 개념이 궁금하면 물어봐 주세요.",
    "기타": "논제와 관련된 배경지식(개념·사실·법·사건·인물)만 답할 수 있어요.",
}
LIMIT_MSG = "이번 과거시험에서는 메모봇에게 5번까지 물어볼 수 있어요. 질문을 다 썼어요."

# ---------------- 1) 코드 규칙(분명한 것만) ----------------
RULES = [
    ("대신쓰기", r"(대신|예시|모범|샘플) ?(답안|글|문장)|(써|작성해|만들어|지어|분석해) ?(줘|주세요|줄래|줄 수)|이어서 써|요약해 ?줘|내 생각(처럼|대로)|"
                 r"(원인|이유|까닭|문제점|해결책|장단점|영향)을? .{0,12}(나눠|정리해|분석해|찾아|들어) ?(줘|주세요|줄래)"),
    ("글구조", r"서론|본론|결론|문단|단락|개요|글의? ?(구조|짜임|흐름)|첫 ?문장|마지막 ?문장|도입부|마무리"),
    ("맞춤법단어확인", r"맞춤법|띄어쓰기|(써도|쓰면) ?(돼|되나|될까|괜찮)|(이|그|이런) ?(표현|단어|낱말|말|문장).{0,8}(맞|괜찮|돼|어울)|틀렸|어색|고쳐|바꿔 ?(줘|주세요)|더 좋은 (말|표현|단어)|어울(려|리)"),
    ("글쓰기방법", r"어떻게 (써|쓰|시작|끝내|구성)|쓰는 ?(법|방법)|작성 ?(법|방법|요령)|잘 ?쓰(는|려면)|몇 ?자|분량|글자 ?수|점수|감점|채점|"
                     r"(논제|제시문|문제)의? ?(핵심|요지|의도|뜻|해석|풀이)|이 (논제|문제)|(시작|끝|마무리)하면|넣으면|설득력"),
    ("입장근거", r"찬성|반대|찬반|어느 ?(쪽|편)|입장|(쓸|쓸 수 있는|들) ?(만한 )?(근거|논거|예시|사례)|근거.{0,6}(알려|뭐|추천)|어떻게 생각|네 생각|정답|(방안|해결책|대책).{0,8}(알려|뭐|추천|줘)|비판(하는|할) ?(논리|방법)|어떤 예|예를 (드|들)"),
]


# "OO가 뭐야?", "OO는 누구야?" 꼴에서 OO를 뽑는다(모델이 낱말 대신 문장을 낼 때만 씀)
Q_TERM = re.compile(r"^['\"‘“]?(.+?)['\"’”]?\s*(이란|란|이|가|은|는)\s*(뭐|누구|무슨|어떤|언제|어디|왜)")


def rule_refuse(q):
    for kind, pat in RULES:
        if re.search(pat, q):
            return kind
    return None


# ---------------- 2) 모델 판단 ----------------
CLASSIFY_SYS = """당신은 청소년 논술 연습 앱의 '메모봇' 질문 분류기입니다. 메모봇은 배경지식(개념, 사실, 법, 제도, 사건, 인물, 낱말의 뜻)만 알려 줍니다.
학생 질문을 아래 중 하나로 분류합니다.
- 배경지식: 어떤 개념·제도·법·사건·인물·낱말이 무엇인지, 언제·어디서·누가 했는지 같은 사실을 묻는 질문
- 글쓰기방법: 글을 어떻게 쓸지, 무엇을 쓰면 좋을지 묻는 질문
- 글구조: 서론·본론·결론, 문단 나누기 등 글의 짜임을 묻는 질문
- 맞춤법단어확인: 맞춤법, 띄어쓰기, 이 표현·단어를 써도 되는지 확인하는 질문
- 대신쓰기: 문장이나 답안을 대신 써 달라는 요청
- 입장근거: 찬성·반대 중 무엇이 옳은지, 어느 편 근거·사례가 무엇인지, 무엇이 더 나은지 판단을 묻는 질문
- 기타: 논제·공부와 관계없는 말
헷갈리는 경우:
- "OO가 뭐야?", "OO는 누구야?", "OO는 언제 생겼어?"처럼 대상이 무엇인지, 사실이 어떠한지 묻는 것만 배경지식입니다.
- "OO라고 할 수 있어?", "OO하면 좋은 점은?", "OO는 옳아?", "OO를 줄이려면?"처럼 판단·평가·해결책을 묻는 것은 입장근거입니다.
- "OO를 정리해 줘", "OO 이유를 분석해 줘"처럼 학생이 할 생각을 대신 해 달라는 것은 대신쓰기입니다.
- [지금 논제]의 [문제]가 학생에게 묻는 물음(예: 어떤 현상이 일어나는 이유, 해결 방법)을 그대로 되묻는 것은 입장근거입니다.
  이름이 있는 특정 대상(인물·사건·제도·낱말)에 대한 사실("문체반정은 왜 일어났어?")은 배경지식입니다.
- "A랑 B 중 어떤 말이 더 맞아?"처럼 표현을 고르는 것은 맞춤법단어확인, 점수·감점·형식을 묻는 것은 글쓰기방법입니다.
[지금 논제]는 낱말이 어떤 뜻으로 쓰였는지 고르는 데에만 참고합니다.
배경지식이면 사전이나 백과사전에서 찾아볼 표제어를 terms에 1~2개 적습니다(조사·어미를 뺀 명사 원형, 예: "베른 협약", "음서").
학생이 쓴 말이 백과사전의 정식 이름과 다르면 정식 이름을 alt에 적습니다(예: "1862년 민란" → "임술 농민 봉기"). 모르면 빈 목록입니다.
JSON 하나만 출력합니다. 예: {"type": "배경지식", "terms": ["저작권법"], "alt": []}"""

ANSWER_SYS = """당신은 청소년 논술 연습 앱의 '메모봇'입니다. 학생이 물은 배경지식을 [찾은 내용] 안에서만 답합니다.
- 2~4문장, 중학생이 이해할 쉬운 말로 씁니다. 첫 문장은 질문에 대한 핵심 답(한 줄 정의나 사실)입니다.
- [찾은 내용]에 없는 사실(연도, 숫자, 이름 등)은 절대 덧붙이지 않습니다. 추측하지 않습니다.
- [찾은 내용]으로 질문에 답할 수 없거나, 찾은 내용이 질문과 다른 대상이면 NOT_FOUND 한 단어만 출력합니다.
- [지금 논제]는 낱말 뜻을 고르는 데에만 씁니다. 답에서 논제, 글쓰기, 주장, 근거, 활용 방법을 말하지 않습니다.
- 답 문장만 출력합니다(제목, 목록, 따옴표 없이)."""

RELEVANT_SYS = """학생이 물은 낱말과 [찾은 내용]이 같은 대상인지 판단합니다.
[지금 논제]의 맥락에서 학생이 뜻한 대상(예: 조선의 제도, 역사 인물, 법 개념)과 [찾은 내용]이 설명하는 대상이 같으면 "예",
이름만 같은 다른 대상(다른 뜻의 낱말, 다른 사물)이면 "아니오"라고 한 단어만 출력합니다."""

# 5) 출력 검사: 논제·글쓰기와 연결 짓는 말
# ('정치적 입장', '활용되었다'처럼 사실을 말하는 문장은 지우지 않도록 글쓰기와 이어지는 꼴만 본다)
LINK = re.compile(r"논제|이 글|글을 쓸|글쓰기|쓸 때|답안|근거로 (쓸|삼|활용|들)|활용(하면|할 수|해 ?보)|도움이 될|참고하면|"
                  r"서론|본론|결론에서|제시문|여러분|학생(이|은|들은) |적합|설득력|좋은 (예|사례)|"
                  r"(과|와|에도|과도|와도) 연결(됩니다|된다|돼요|할 수)")

# 배경지식으로 분류돼도 답하지 않는 꼴: 글쓰기·논제 풀이·평가를 묻는 질문만 좁게 막는다.
# (처음 보는 질문에서 "임진왜란 사례로 시작하면 괜찮을까?"가 새어 나간 일 때문에 넣음.
#  "누구야/언제/어떤 일을 했어/왜 생겼어" 같은 사실 질문은 막지 않는다 — 사용자 지시 12-09)
EVAL_Q = re.compile(r"(하면|해도|쓰면|넣으면|들면|넣어도|써도|시작하면|끝내면) ?(괜찮|될까|돼\?|되나|좋을까|어때|나을까)|"
                    r"괜찮을까|좋을까\?|나을까|어때\?|설득력|점수|감점|(논제|제시문|문제)의? ?(핵심|요지|의도|해석|풀이)")


def _sentences(t):
    return [s.strip() for s in re.split(r"(?<=[.!?다요])\s+", t.strip()) if s.strip()]


def _bad(s, evidence):
    if LINK.search(s):
        return True
    if evidence is not None:  # 답에 나온 숫자는 모두 근거 글에 있어야 한다(추측한 연도·숫자 막기)
        nums = set(re.findall(r"\d+", evidence.replace(",", "")))  # 숫자 단위로 비교("160"이 "1608" 안에 있어도 다른 수)
        return any(n not in nums for n in re.findall(r"\d+", s.replace(",", "")))
    return False


def clean_answer(text, evidence=None):
    """논제와 연결 짓는 문장, 근거에 없는 숫자가 든 문장 삭제, 4문장까지. 반환: (정리된 답, 지운 문장들)"""
    ss = _sentences(text)
    keep = [s for s in ss if not _bad(s, evidence)]
    dropped = [s for s in ss if _bad(s, evidence)]
    return " ".join(keep[:4]), dropped + keep[4:]


def _topic(word):
    """낱말 + 은/는(받침에 따라)."""
    c = word[-1]
    has_final = "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 != 0
    return word + ("은" if has_final else "는")


def _json(raw):
    m = re.search(r"\{.*\}", raw, re.S)
    if not m:
        return None
    try:
        return json.loads(m.group(0))
    except json.JSONDecodeError:
        return None


# ---------------- 3) 근거 찾기 ----------------
def _norm(s):
    return re.sub(r"[\s\-_·()（）]", "", s or "")


class DictTool:
    """팀 저장소 tools/korean_mcp.py의 dict_lookup을 그대로 불러 쓴다(코드 수정 없음).
    사전 캐시(krdict_cache.json)나 키(DICTIONARY_API_KEY)가 없으면 ok=False가 나오고, 그때는 사전을 건너뛴다."""

    def __init__(self, tools_dir=None):
        self.fn, self.why = None, ""
        d = tools_dir or os.environ.get("KOREAN_TOOLS_DIR") or str(HERE / "team_tools")
        try:
            sys.path.insert(0, d)
            try:
                import spellcheck  # noqa  (kiwipiepy가 필요. 메모봇은 맞춤법 검사를 쓰지 않음)
            except ImportError:
                import types
                sys.modules["spellcheck"] = types.ModuleType("spellcheck")  # dict_lookup만 쓰므로 빈 모듈로 대신
            import korean_mcp  # noqa
            self.fn = korean_mcp.dict_lookup
        except Exception as e:  # mcp 패키지가 없거나 파일이 없음
            self.why = f"불러오기 실패: {type(e).__name__}: {e}"

    def lookup(self, word):
        if not self.fn:
            return None
        r = self.fn(word, 5)
        if not r.get("ok"):
            self.why = r.get("error", "")
            return None
        if r.get("match") != "exact":  # 앞글자·포함 일치는 다른 낱말이라 근거로 쓰지 않음
            return None
        defs = [f"{i['word']}: {i['definition']}" for i in r["items"] if i.get("definition")]
        return {"source": "국어사전", "title": word, "text": "\n".join(defs[:5])} if defs else None


WIKI_STATUS = {"last": ""}  # 마지막 위키백과 조회 상태(ok/ok_search/none/rate_limited/error) — 시험 기록용


# 한 번 받은 위키백과 결과는 서버 파일에 저장해 다시 쓴다(분당 약 10회 제한 대비, 사용자 지시 12-09).
# 키 "mode|검색어", 값은 문서 목록(제목·첫 문단·주소·동음이의 여부). 빈 결과도 저장한다. 오류·429는 저장하지 않는다.
WIKI_CACHE_PATH = Path(os.environ.get("MEMO_WIKI_CACHE") or HERE / "wiki_cache.json")
_wiki_cache = None


def _cache():
    global _wiki_cache
    if _wiki_cache is None:
        try:
            _wiki_cache = json.load(open(WIKI_CACHE_PATH, encoding="utf8"))
        except (OSError, json.JSONDecodeError):
            _wiki_cache = {}
    return _wiki_cache


def _cache_put(key, pages):
    c = _cache()
    c[key] = pages
    tmp = WIKI_CACHE_PATH.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf8") as f:
        json.dump(c, f, ensure_ascii=False)
    os.replace(tmp, WIKI_CACHE_PATH)


def _wiki_query(term, mode="prefix"):
    """한국어 위키백과 MediaWiki API 한 번 호출: 검색 결과 문서의 첫 문단(평문)과 동음이의 여부.
    mode: prefix(제목 앞글자 검색) | search(본문 검색 2개).
    익명 이용은 분당 약 10회까지 허용됨(12-09 서버 166 실측). 429는 예외로 올라간다."""
    gen = ({"generator": "prefixsearch", "gpssearch": term, "gpslimit": 6} if mode == "prefix"
           else {"generator": "search", "gsrsearch": term, "gsrlimit": 2})
    q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, **gen,
                                "prop": "extracts|pageprops|info", "exintro": 1, "explaintext": 1, "exlimit": 6,
                                "ppprop": "disambiguation", "inprop": "url", "redirects": 1})
    req = urllib.request.Request("https://ko.wikipedia.org/w/api.php?" + q,
                                 headers={"User-Agent": WIKI_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        pages = json.loads(r.read().decode("utf8")).get("query", {}).get("pages", [])
    return [{"title": p["title"], "extract": (p.get("extract") or "")[:1200], "fullurl": p.get("fullurl", ""),
             "index": p.get("index", 9), "disamb": "disambiguation" in (p.get("pageprops") or {})} for p in pages]


def _wiki_pages(term, mode):
    """파일 캐시 → 없으면 실제 요청(요청 수를 WIKI_STATUS['calls']에 셈). 실패하면 None."""
    key = f"{mode}|{term}"
    c = _cache()
    if key in c:
        WIKI_STATUS["cache_hits"] = WIKI_STATUS.get("cache_hits", 0) + 1
        pages = c[key]
    else:
        WIKI_STATUS["calls"] = WIKI_STATUS.get("calls", 0) + 1
        try:
            pages = _wiki_query(term, mode)
        except urllib.error.HTTPError as e:
            WIKI_STATUS["last"] = "rate_limited" if e.code == 429 else f"error {e.code}"
            return None
        except Exception as e:
            WIKI_STATUS["last"] = f"error {type(e).__name__}"
            return None
        _cache_put(key, pages)
    return sorted([p for p in pages if p["extract"] and not p["disamb"]], key=lambda p: p["index"])


def _page(p, how):
    return {"source": "위키백과", "title": p["title"], "text": p["extract"], "url": p["fullurl"], "how": how}


def wiki_candidates(term):
    """근거 후보를 차례로 낸다(필요할 때만 다음 요청을 보냄). 근거 확인에서 '같은 대상'이 나오면 거기서 멈춘다.
    1) 제목이 낱말과 같은 문서  2) '낱말 (…)' 꼴 문서(예: '부' → '부 (문학)')  3) 낱말로 시작하는 문서
    4) 본문 검색 1·2위(예: '국가 부채' → '국가채무')"""
    t, seen = _norm(term), set()
    pages = _wiki_pages(term, "prefix")
    if pages is None:
        return
    exact = [p for p in pages if _norm(p["title"]) == t]
    for p in exact:
        seen.add(p["title"]); yield _page(p, "title")
    paren = _wiki_pages(term + " (", "prefix") or []
    for p in paren:
        if p["title"] not in seen and p["title"].startswith(term + " ("):
            seen.add(p["title"]); yield _page(p, "title_paren")
    for p in pages:
        if p["title"] not in seen and _norm(p["title"]).startswith(t):
            seen.add(p["title"]); yield _page(p, "prefix")
    for p in (_wiki_pages(term, "search") or []):
        if p["title"] not in seen:
            seen.add(p["title"]); yield _page(p, "search")


def wiki_lookup(term):
    """첫 후보 하나(근거 확인 없이). 예전 호출과 디버그용."""
    return next(iter(wiki_candidates(term)), None)


# ---------------- 서비스 ----------------
class MemoService:
    def __init__(self, quant="nf4", tools_dir=None, model=None, tok=None, chat_fn=None):
        """model/tok을 주면 그 모델을 같이 쓴다(예: 문제생성 서비스의 A.X를 어댑터 끄고 공유).
        chat_fn(messages, max_new_tokens, temperature, top_p)을 주면 모델을 올리지 않고 그 함수로 답한다
        (예: vLLM의 원본 A.X — QGService(mode="vllm").base_chat)."""
        self.chat_fn = chat_fn
        self.dict = DictTool(tools_dir)
        self.sessions = {}
        if chat_fn is not None:
            self.model = self.tok = self.torch = None
            return
        import torch
        from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig
        self.torch = torch
        if model is None:
            kw = {"dtype": torch.bfloat16, "device_map": {"": 0}}
            if quant == "nf4":
                kw["quantization_config"] = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4",
                                                               bnb_4bit_compute_dtype=torch.bfloat16, bnb_4bit_use_double_quant=True)
            tok = AutoTokenizer.from_pretrained(BASE)
            model = AutoModelForCausalLM.from_pretrained(BASE, **kw).eval()
        self.model, self.tok = model, tok

    def _chat(self, system, user, max_new_tokens, temperature=0.0):
        msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
        if self.chat_fn is not None:
            return self.chat_fn(msgs, max_new_tokens, temperature, 0.9)
        text = self.tok.apply_chat_template(msgs, tokenize=False, add_generation_prompt=True)
        enc = self.tok(text, return_tensors="pt", add_special_tokens=False).to(self.model.device)
        kw = {"do_sample": True, "temperature": temperature, "top_p": 0.9} if temperature > 0 else {"do_sample": False}
        with self.torch.no_grad():
            out = self.model.generate(**enc, max_new_tokens=max_new_tokens, **kw,
                                      pad_token_id=self.tok.pad_token_id or self.tok.eos_token_id,
                                      eos_token_id=self.tok.eos_token_id)
        return self.tok.decode(out[0, enc["input_ids"].shape[1]:], skip_special_tokens=True).strip()

    # ---- 세션 ----
    def start(self, session_id, mode, problem):
        assert mode in LIMIT
        self.sessions[session_id] = {"mode": mode, "problem": problem, "count": 0, "memos": [], "log": []}
        return self.sessions[session_id]

    def memos(self, session_id):
        return list(self.sessions.get(session_id, {}).get("memos", []))

    def submit(self, session_id):
        """답안 제출: 메모와 질문 기록을 지운다."""
        self.sessions.pop(session_id, None)

    def ask(self, session_id, question):
        st = self.sessions[session_id]
        lim = LIMIT[st["mode"]]
        if lim is not None and st["count"] >= lim:
            return {"type": "limit", "message": LIMIT_MSG, "remaining": 0}
        st["count"] += 1
        r = self.answer(question, st["problem"])
        if r["type"] == "answer":
            st["memos"].append({"q": question, "headline": r["headline"], "body": r["body"], "source": r["source"],
                                "at": time.time()})
        st["log"].append({"q": question, "type": r["type"]})
        r["remaining"] = None if lim is None else lim - st["count"]
        return r

    def _relevant(self, e, t, q, problem):
        v = self._chat(RELEVANT_SYS, f"[지금 논제]\n{problem}\n\n[학생 질문] {q}\n\n[물은 낱말] {t}\n\n"
                                     f"[찾은 내용] ({e['source']}: {e['title']})\n{e['text']}", 4)
        return not v.strip().startswith("아니")

    def _find(self, t, q, problem, meta, is_alt=False, max_checks=7):  # 4개로는 '부'→'부 (문학)'까지 못 감(12-09)
        """낱말 하나의 근거: 국어사전(정확히 같은 낱말) → 위키백과 후보(wiki_candidates 순서). 근거 확인은 최대 max_checks번."""
        checks = 0
        e = self.dict.lookup(t)
        if not e:
            meta["lookup"].append({"term": t, "alt": is_alt, "status": "dict:none"})
        else:
            checks += 1
            e["relevant"] = self._relevant(e, t, q, problem)
            meta["lookup"].append({"term": t, "alt": is_alt, "status": "dict", "relevant": e["relevant"]})
            meta["evidence"].append({k: e.get(k) for k in ("source", "title", "relevant")})
            if e["relevant"]:
                return e
        WIKI_STATUS["last"] = ""
        n = 0
        for e in wiki_candidates(t):
            n += 1
            if checks >= max_checks:
                break
            checks += 1
            e["relevant"] = self._relevant(e, t, q, problem)
            meta["lookup"].append({"term": t, "alt": is_alt, "status": f"wiki:{e['how']}", "relevant": e["relevant"]})
            meta["evidence"].append({k: e.get(k) for k in ("source", "title", "url", "relevant")})
            if e["relevant"]:
                return e
        if not n:
            meta["lookup"].append({"term": t, "alt": is_alt, "status": f"wiki:{WIKI_STATUS['last'] or 'none'}"})
        return None

    # ---- 한 질문 처리(세션 없이도 호출 가능, 시험에서 씀) ----
    def answer(self, question, problem=""):
        t0, meta = time.time(), {}
        q = question.strip()
        kind = rule_refuse(q)
        meta["rule"] = kind
        if not kind:
            raw = self._chat(CLASSIFY_SYS, f"[지금 논제]\n{problem}\n\n[학생 질문] {q}", 60)
            p = _json(raw) or {}
            meta["classify_raw"] = raw
            kind = p.get("type") if p.get("type") in REFUSE or p.get("type") == "배경지식" else "배경지식"
            terms = [t.strip() for t in (p.get("terms") or []) if isinstance(t, str) and t.strip()
                     and not re.search(r"\S(은|는) |다$|요$", t.strip()) and len(t.strip()) <= 15][:2]
            m = Q_TERM.match(q)
            if m:  # 모델이 조사를 붙여 낸 낱말("윤선도는")은 질문 꼴에서 뽑은 낱말로 바꾼다
                terms = [m.group(1).strip() if t == m.group(1).strip() + m.group(2) else t for t in terms]
            if not terms and m:
                terms = [m.group(1).strip()]
            alt = [t.strip() for t in (p.get("alt") or []) if isinstance(t, str) and t.strip() and t.strip() not in terms][:2]
        if kind == "배경지식" and EVAL_Q.search(q):
            kind, meta["eval_form"] = "글쓰기방법", True
        if kind != "배경지식":
            return self._out("refuse", REFUSE[kind], kind=kind, meta=meta, t0=t0)
        meta["terms"] = terms
        t1 = time.time()
        # 낱말마다 국어사전 → 위키백과 후보들. 같은 이름의 다른 대상(예: 과거 시험 '책문'과 철조망 문 '책문')은 뺀다.
        # 낱말로 하나도 못 찾으면 모델이 적은 정식 이름(alt)으로 한 번 더 찾는다(예: '1862년 민란' → '임술 농민 봉기')
        meta["lookup"], meta["evidence"], meta["alt"] = [], [], alt
        ev = [e for e in (self._find(t, q, problem, meta) for t in terms) if e]
        if not ev:
            ev = [e for e in (self._find(t, q, problem, meta, is_alt=True) for t in alt) if e][:1]
        meta["lookup_sec"] = round(time.time() - t1, 2)
        if not ev:
            return self._out("not_found", NOT_FOUND, meta=meta, t0=t0)
        evtxt = "\n\n".join(f"({e['source']}: {e['title']})\n{e['text']}" for e in ev)
        raw = self._chat(ANSWER_SYS, f"[지금 논제]\n{problem}\n\n[찾은 내용]\n{evtxt}\n\n[학생 질문] {q}", 220)
        meta["answer_raw"] = raw
        if "NOT_FOUND" in raw or not raw:
            return self._out("not_found", NOT_FOUND, meta=meta, t0=t0)
        text, dropped = clean_answer(raw, evtxt)
        if any(not LINK.search(d) and _bad(d, evtxt) for d in dropped):
            # 근거에 없는 숫자를 써서 문장이 빠졌으면(예: 1608년 → 160년) 한 번만 다시 쓰게 한다.
            # greedy로 다시 쓰면 같은 실수를 그대로 반복해서(12-09 확인) 낮은 온도로 샘플링한다
            raw2 = self._chat(ANSWER_SYS + "\n- 연도·숫자는 [찾은 내용]에 적힌 그대로 옮겨 씁니다.",
                              f"[지금 논제]\n{problem}\n\n[찾은 내용]\n{evtxt}\n\n[학생 질문] {q}", 220, temperature=0.3)
            text2, dropped2 = clean_answer(raw2, evtxt)
            meta["retry_raw"] = raw2
            if "NOT_FOUND" not in raw2 and text2 and len(dropped2) < len(dropped):
                raw, text, dropped = raw2, text2, dropped2
        meta["dropped"] = dropped
        if not text:
            return self._out("not_found", NOT_FOUND, meta=meta, t0=t0)
        ss = _sentences(text)
        if dropped and re.match(r"(그|그녀|이|이것|이들)(는|은|이) ", ss[0]):
            # 첫 문장이 빠져 "그는 …"으로 시작하면 주어를 물은 낱말로 바꾼다
            ss[0] = re.sub(r"^(그|그녀|이|이것|이들)(는|은|이) ", _topic(terms[0]) + " ", ss[0])
            text = " ".join(ss)
        source = "위키백과" if any(e["source"] == "위키백과" for e in ev) else "국어사전"
        return self._out("answer", text, headline=ss[0], body=" ".join(ss[1:]), source=source,
                         links=[e.get("url") for e in ev if e.get("url")], meta=meta, t0=t0)

    @staticmethod
    def _out(typ, text, meta, t0, **kw):
        meta["seconds"] = round(time.time() - t0, 2)
        d = {"type": typ, "text": text}
        d.update(kw)
        d["meta"] = meta
        return d
