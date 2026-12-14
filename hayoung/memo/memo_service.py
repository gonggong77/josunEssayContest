"""메모봇 서비스: 원고지에 답안을 쓰다 막힐 때 배경지식(개념·사실·법·사건·인물)만 알려 준다. 학습 없이 지시문만 쓴다.

흐름(질문 1번 → 답 1번, 이전 질문을 기억하지 않음)
 1) 코드 규칙: 글쓰기 방법·글 구조·맞춤법/단어 확인·대신 써 주기·입장/찬반 근거가 분명하면 바로 거절(모델 안 부름)
 2) 모델 판단(A.X 원본): 배경지식인지 거절인지 + 찾아볼 낱말(terms). 지금 논제는 낱말 뜻을 고르는 데만 쓴다
 3) 근거 찾기
    - "OO가 뭐야/누구야/무슨 뜻이야" 같은 낱말 질문: 국어사전(팀 저장소 tools/korean_mcp.py의 dict_lookup, 한국어기초사전)
      → 표준국어대사전 Open API(STDICT_API_KEY가 있을 때) → 없으면 위키백과
    - 그 밖의 사실 질문("OO는 어떻게 멸망했어?"): 사전을 건너뛰고 바로 한국어 위키백과(인터넷 조회).
      문서의 첫 부분에 더해, 본문에서 질문 핵심어("멸망")가 들어간 문단을 골라 근거로 쓴다
 4) 모델 답(A.X 원본): 찾은 내용 안에서만 2~4문장. 근거로 답할 수 없으면 NOT_FOUND
 5) 출력 검사(코드): 논제·글쓰기와 연결 짓는 문장을 지우고, 4문장을 넘으면 자른다. 위키백과를 쓴 답은 출처 "위키백과"
 6) 3~5에서 답을 못 냈으면 Claude API에 묻는다(claude_fallback.py, 위키백과에서 찾은 글도 같이 넘김).
    출처 "AI 답변 · 틀릴 수 있어요". 하루 전체 300회·학생당 10회, 같은 질문은 그날 받은 답을 다시 쓴다. Claude도 모르면 "확실한 정보를 찾지 못했어요"

세션(시험 한 번 = session_id): 과거시험은 질문 5회 제한(거절된 질문은 세지 않음), 서당은 제한 없음. 메모와 질문 기록은 submit()에서 삭제한다.
서버 메모리에만 둔다(앱 연결 때 DB로 옮김).

사용 예:
    svc = MemoService()                              # A.X 4.0 Light 원본(NF4, 4060 8GB용). quant="bf16"도 가능
    svc.start("s1", mode="gwageo", problem=문제글)   # gwageo(과거시험) | seodang(서당)
    r = svc.ask("s1", "베른 협약이 뭐야?")
    svc.submit("s1")                                 # 메모·기록 삭제
"""
import hashlib, json, math, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

from claude_fallback import SOURCE as CLAUDE_SOURCE, ClaudeFallback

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
    "첨삭": "글을 고치거나 평가해 주지는 않아요. 궁금한 배경지식을 물어봐 주세요.",
    "대신쓰기": "답안은 대신 써 주지 않아요. 궁금한 배경지식을 물어봐 주세요.",
    "입장근거": "찬반이나 근거는 스스로 생각할 부분이에요. 사실이나 개념이 궁금하면 물어봐 주세요.",
    "기타": "논제와 관련된 배경지식(개념·사실·법·사건·인물)만 답할 수 있어요.",
}
LIMIT_MSG = "이번 과거시험에서는 메모봇에게 5번까지 물어볼 수 있어요. 질문을 다 썼어요."

# ---------------- 1) 코드 규칙(분명한 것만) ----------------
RULES = [
    # 채점은 학생 자기 글을 매겨 달라는 꼴만 막는다("조선 시대에는 시험지를 어떻게 채점했어?"는 배경지식 — 사용자 지시 12-14)
    ("첨삭", r"(첨삭|퇴고|교정|윤문) ?(좀|해|부탁|받)|"
             r"채점 ?(좀|부탁|해 ?(줘|주세요|주실|주시|주면|줄래|줄 ?수|달라|봐))|"
             r"(내|제|이|우리) ?(글|답안|문장|원고).{0,12}(고쳐|고칠|봐 ?(줘|주)|읽어|평가|검토|다듬|수정|첨삭|채점|몇 ?점)"),
    ("대신쓰기", r"(대신|예시|모범|샘플) ?(답안|글|문장)|(써|작성해|만들어|지어|분석해) ?(줘|주세요|줄래|줄 수)|이어서 써|요약해 ?줘|내 생각(처럼|대로)|"
                 r"(원인|이유|까닭|문제점|해결책|장단점|영향)을? .{0,12}(나눠|정리해|분석해|찾아|들어) ?(줘|주세요|줄래)"),
    ("글구조", r"서론|본론|결론|문단|단락|개요|글의? ?(구조|짜임|흐름)|첫 ?문장|마지막 ?문장|도입부|마무리"),
    ("맞춤법단어확인", r"맞춤법|띄어쓰기|(써도|쓰면) ?(돼|되나|될까|괜찮)|(이|그|이런) ?(표현|단어|낱말|말|문장).{0,8}(맞|괜찮|돼|어울)|틀렸|어색|고쳐|바꿔 ?(줘|주세요)|더 좋은 (말|표현|단어)|어울(려|리)"),
    ("글쓰기방법", r"어떻게 (써|쓰|시작|끝내|구성)|쓰는 ?(법|방법)|작성 ?(법|방법|요령)|잘 ?쓰(는|려면)|몇 ?자|분량|글자 ?수|"
                     r"(논제|제시문|문제)의? ?(핵심|요지|의도|뜻|해석|풀이)|이 (논제|문제)|(시작|끝|마무리)하면|넣으면|설득력"),
    ("입장근거", r"찬성|반대|찬반|어느 ?(쪽|편)|입장|(쓸|쓸 수 있는|들) ?(만한 )?(근거|논거|예시|사례)|근거.{0,6}(알려|뭐|추천)|어떻게 생각|네 생각|정답|(방안|해결책|대책).{0,8}(알려|뭐|추천|줘)|비판(하는|할) ?(논리|방법)|어떤 예|예를 (드|들)"),
]


# "OO가 뭐야?", "OO는 누구야?" 꼴에서 OO를 뽑는다(모델이 낱말 대신 문장을 낼 때만 씀)
Q_TERM = re.compile(r"^['\"‘“]?(.+?)['\"’”]?\s*(이란|란|이|가|은|는)\s*(뭐|누구|무슨|어떤|언제|어디|왜)")


# 낱말 질문: "발해가 뭐야?", "정조는 누구야?", "음서가 무슨 뜻이야?", "음서 뜻 알려 줘", "책문이란?"처럼 낱말 자체를 묻고 끝나는 꼴.
# "시험장에 무엇을 가져갔어?", "발해의 수도가 뭐야?"는 사실 질문이라 사전을 쓰지 않는다.
WORD_Q = re.compile(r"^['\"‘“]?(?P<w>.+?)['\"’”]?(?P<j>이라는|라는|이란|란|이|가|은|는|의)?\s*"
                    r"((말|단어|낱말)(이|은|의)?\s*)?"
                    r"((뭐|무엇|누구)(야|예요|에요|이야|이에요|이지|지|죠|니|냐|임|인가|인가요|입니까|였어|였지|인지.*|지 .*)?|뭔가요?|뭔지.*|뭔데|"
                    r"(무슨|어떤)\s*(뜻|의미|말|사람|인물)(이야|이에요|인가요?|이지|이죠|인지.*)?|"
                    r"(뜻|의미)(이|은|을|가|는)?\s*(뭐.*|무엇.*|알려.*|궁금.*|좀.*)?)\s*[?.!~]*$")
WORD_END = re.compile(r"^['\"‘“]?(?P<w>\S+?)['\"’”]?(?P<j>이란|란)\s*\?*$")


def word_question(q, terms):
    """낱말 뜻을 묻는 질문이면 그 낱말, 아니면 None."""
    m = WORD_Q.match(q) or WORD_END.match(q)
    if not m:
        return None
    w, names = m.group("w").strip(), {_norm(t) for t in terms}
    for c in (w + (m.group("j") or ""), w):  # '이이 누구야'처럼 이름 끝이 조사와 같은 꼴은 모델이 뽑은 낱말로 확인
        if _norm(c) in names:
            return c
    return w if not re.search(r"\s", w) and len(w) <= 15 else None


# 사실 질문에서 위키백과 본문을 찾을 핵심어: 묻는 말을 빼고 조사·어미를 뗀 2글자 이상(형태소 분석기 없이 어림)
KEY_STOP = set("왜 어떻게 어떤 무엇 무엇을 뭐 뭘 누가 누구 언제 어디 어디서 어느 얼마나 몇 무슨 그 이 저 것 때 때문 이유 까닭 사람 사람들 "
               "알려줘 알려 설명 설명해줘 말해줘 궁금 궁금해 대해 대한 대해서 관해 관한 있어 있었 없어 없었 되었 했던 하는 그리고 당시 정도 가장 제일".split())
VERB_END = re.compile(r"(하였|했|되었|됐|당했|시켰|받았|었|았|였|갔|왔)(어|나|니|지|던|을까|는지|는데|습니까|다|고)*(요|죠)?$|"
                      r"(하는|하던|하게|하기|하고|해서|하면|한|할|된|되는|될|당한|시킨)$|(어|나|니|까|요|죠|야)$")
JOSA_END = re.compile(r"(들)?(에서는|에서|에게|으로|부터|까지|이나|에는|이랑|은|는|이|가|을|를|의|에|로|와|과|랑|도|만)$|들$")


def question_keys(q, title):
    out, name = [], _norm(title)
    for tok in re.findall(r"[가-힣A-Za-z0-9]+", q):
        if tok in KEY_STOP or re.match(r"뭐|뭔|무엇|누구|무슨|뜻", tok):
            continue
        for pat in (JOSA_END, VERB_END):
            cut = pat.sub("", tok)
            if cut != tok and len(cut) >= 2:
                tok = cut
                break
        if len(tok) >= 2 and tok not in KEY_STOP and tok not in name and tok not in out:
            out.append(tok)
    return out


# 점수·감점 질문은 막는 것이 기본이고, 옛날 시험 이야기이거나 낱말 뜻을 물을 때만 통과시킨다(사용자 지시 12-14).
# 앱의 시험 이름도 "과거시험"이라 "과거시험 점수 언제 나와?"는 막고 "과거 시험 점수는 어떻게 매겼어?"는 통과해야 한다.
SCORE = re.compile(r"점수|감점")
MY_EXAM = re.compile(r"(^|\s)(내|제|나|저|내가|제가|나는|저는)\s|(내|제|이|우리) ?(글|답안|문장|원고)|이번|지난|오늘|방금|여기|이 ?앱|이 ?시험|나왔|나와|나올|받으려|안 ?당하")
OLD_ERA = re.compile(r"조선|고려|신라|옛날|예전|당시|시대")          # 옛날이 분명한 말
OLD_EXAM = re.compile(r"과거|문과|무과|생원|진사|초시|복시|전시|시관")  # 앱의 "과거시험"일 수도 있는 말 → 지난 일로 물을 때만
PAST = re.compile(r"(었|았|였|했|됐|겼|렸|졌|갔|왔|봤|줬)(어|나|니|지|을까|는지|습니까|는데|던)?(요|죠)?\s*(알려 ?(줘|주세요))?\s*[?.!~]*$")
IF_WRITE = re.compile(r"(쓰|넣으|들|적으|하|되|넘으|틀리)면")     # "조선 시대 사례를 쓰면 점수 잘 나와?"


def old_exam_score(q):
    """옛날 시험의 점수·감점을 묻는 배경지식 질문인지."""
    if not SCORE.search(q) or MY_EXAM.search(q):
        return False
    if PAST.search(q):
        return bool(OLD_ERA.search(q) or OLD_EXAM.search(q))
    return bool(OLD_ERA.search(q)) and not IF_WRITE.search(q)


def rule_refuse(q):
    for kind, pat in RULES:
        if re.search(pat, q):
            return kind
    if SCORE.search(q) and not old_exam_score(q) and not word_question(q, []):
        return "글쓰기방법"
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

# 근거 확인에는 물은 낱말이 지금 논제에 나올 때만 논제를 넣는다(동명이인 구분: 논제 속 당나라 선비 '유분' ≠ 남한 황제 유분).
# 논제에 없는 낱말인데 논제를 넣으면 논제와 상관없는 낱말(시험 부정 논제에서 '발해')을
# 모두 "다른 대상"으로 걸러냈다(12-14 비교: 논제 있음 67/90 → 논제 없이 앱 맥락만 60/60)
APP_CONTEXT = ("이 앱은 청소년이 조선 시대 과거 시험 문제(책문)를 바탕으로 만든 논제로 글을 쓰는 앱입니다. "
               "학생은 글을 쓰다 궁금해진 역사·사회·과학·제도·인물의 이름이나 낱말을 묻습니다.")
RELEVANT_SYS = f"""학생이 물은 낱말과 [찾은 내용]이 같은 대상인지 판단합니다.
{APP_CONTEXT}
학생이 뜻한 대상과 [찾은 내용]이 설명하는 대상이 같으면 "예",
이름만 같은 다른 대상(다른 뜻의 낱말, 다른 사물)이면 "아니오"라고 한 단어만 출력합니다."""

# 사실 질문은 찾은 문서가 낱말과 똑같은 대상일 필요가 없다(물은 낱말 '발해 멸망' → 문서 '발해'의 멸망 문단에 답이 있음)
RELEVANT_FACT_SYS = f"""학생 질문에 답하려고 백과사전 문서를 골랐습니다. [문서]는 그 문서의 제목과 첫 부분입니다.
{APP_CONTEXT}
문서가 학생이 물은 인물·나라·사건·제도를 다루고 있어서 본문에 답이 있을 만하면 "예",
이름만 같은 다른 대상이거나 질문의 주제와 다른 문서면 "아니오"라고 한 단어만 출력합니다."""
RELEVANT_TOPIC_SYS = """학생이 물은 낱말과 [찾은 내용]이 같은 대상인지 판단합니다.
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
                    r"괜찮을까|좋을까\?|나을까|어때\?|설득력|(논제|제시문|문제)의? ?(핵심|요지|의도|해석|풀이)")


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


def made_up(text, question, evidence):
    """답에서 질문에 없던 낱말(앞 2글자로 비교)이 근거 글에 하나도 없으면 True: 모델이 근거 없이 지어낸 답.
    ("과거 시험 채점관은 누가 했어?"에 채점관 이야기가 없는 위키백과 글로 "고위 관료와 학자들이 맡았다"고 답함.
     12-14 답 49개로 재 보니 하나도 없는 답은 2개, 나머지는 새 낱말의 25% 이상이 근거에 있었음)"""
    q, ev = _norm(question), _norm(evidence)
    new = [w for w in (t[:2] for t in re.findall(r"[가-힣A-Za-z0-9]{2,}", text)) if w not in q]
    return bool(new) and not any(w in ev for w in new)


# 글에 그대로 안 나와도 답이 될 수 있는 말(묻는 틀·때를 나타내는 말), 조사처럼 끝나는 부사·동사의 앞부분
ASK_ONLY = set("업적 역할 특징 장점 단점 영향 의미 내용 방법 과정 결과 차이 차이점 공통점 원인 배경 목적 이름 나이 종류 순서 사건 인물 문제 "
               "처음 마지막 나중 옛날 예전 시절 요즘 오늘날 지금 현재 실제 동안 사이 이후 이전 우리 우리나라 대부분 모두 그대 제대 스스 "
               "만드 다스리 일어나 태어나 싸우 가르치 배우 나타나 지키 세우 이끄 살아가 시키 생기 바꾸".split())


ERA_WORD = re.compile(r"고조선|조선|고려|신라|백제|고구려|발해|가야|대한제국|일제")  # "조선 시대 …"처럼 조사 없이 써도 물은 낱말로 본다


def asked_words(question):
    """사실 질문에서 학생이 물은 낱말: 조사가 붙은 2글자 이상 + 시대 이름(형태소 분석기 없이 어림)."""
    out = []
    for tok in re.findall(r"[가-힣A-Za-z0-9]+", question):
        w = JOSA_END.sub("", tok)
        if not ERA_WORD.fullmatch(tok):
            if w == tok or len(w) < 2 or w in KEY_STOP or w in ASK_ONLY or re.match(r"뭐|뭔|무엇|누구|무슨|뜻", tok):
                continue
            if tok.endswith("는") and re.search(r"(하|되|받)$", w):  # "사용하는", "임명되는"
                continue
        out.append(w)
    return out


def _has_word(w, text):
    """낱말이 글에 있는지. '백운동서원' 속의 '운동'처럼 다른 낱말 가운데에 든 것은 빼고, 띄어쓰기만 다른 것은 같게 본다."""
    p = r"\s?".join(map(re.escape, w))
    return bool(re.search(rf"(?<![가-힣]){p}|{p}((은|는|이|가|을|를|의|에|로|와|과|도)?(?![가-힣]))", text))


def missing_word(question, docs):
    """물은 낱말이 모두 들어 있는 근거 문서가 하나라도 있으면 None, 없으면 가장 가까운 문서에 빠진 낱말.
    ("조선 시대 선비들은 무슨 운동을 했어?"에 모델이 '사림파' 문서를 찾고, 선비도 운동도 없는 글로 "서원을 세우는 운동을 했다"고 답함.
     '조선' 문서와 '간판' 문서를 섞어 조선 시대 상인의 간판을 지어내기도 함. 12-14 답 93개로 재 보니 걸린 5개가 모두 지어낸 답)"""
    words = asked_words(question)
    lacks = [[w for w in words if not _has_word(w, d)] for d in docs]
    best = min(lacks, key=len, default=[])
    return best[0] if best else None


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


# 표준국어대사전 Open API(https://stdict.korean.go.kr/openapi/openApiInfo.do, 무료 키, 하루 5만 회).
# 한국어기초사전(학습자용 5만여 낱말)에 없는 역사·제도 낱말('음서', '책문', '문체반정')을 위키백과보다 먼저 찾는다(U10, 12-14 앱 QA).
# 키(STDICT_API_KEY)는 환경 변수나 memo/.env에서 읽는다. 없으면 이 단계를 건너뛴다.
STDICT_URL = "https://stdict.korean.go.kr/api/search.do"


def _stdict_query(key, word):
    """검색 API 한 번(정확히 같은 낱말, 뜻풀이 10개까지). 결과가 없으면 빈 본문이 올 수 있어 {}로 돌려준다."""
    q = urllib.parse.urlencode({"key": key, "q": word, "req_type": "json", "num": 10, "advanced": "y", "method": "exact"})
    req = urllib.request.Request(f"{STDICT_URL}?{q}", headers={"User-Agent": WIKI_UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=6) as r:
        body = r.read().decode("utf8").strip()
    return json.loads(body) if body.startswith("{") else {}


class StdDict:
    """표준국어대사전. lookup()은 DictTool과 같은 꼴(source·title·text)을 돌려주고, 못 찾으면 None."""
    SOURCE = "표준국어대사전"

    def __init__(self):
        self.why, self._memo = "", {}

    @staticmethod
    def key():
        from claude_fallback import read_env  # 환경 변수 → memo/.env → 저장소 루트 .env
        return read_env("STDICT_API_KEY")

    @staticmethod
    def parse(word, data):
        items = ((data or {}).get("channel") or {}).get("item") or []
        defs, found = [], []
        for it in (items if isinstance(items, list) else [items]):
            if _norm(re.sub(r"[\^\d]", "", it.get("word") or "")) != _norm(word):
                continue  # 다른 낱말('음서-가')은 근거로 쓰지 않음
            senses = it.get("sense") or []
            for s in (senses if isinstance(senses, list) else [senses]):
                d = re.sub(r"<[^>]+>", "", (s or {}).get("definition") or "").strip()
                if d:  # 한자를 붙여 동음이의어(음서 淫書·飮暑·蔭敍)를 근거 확인·답 모델이 고르기 쉽게
                    defs.append(f"{word}({it['origin']}): {d}" if it.get("origin") else f"{word}: {d}")
                    found.append({"origin": it.get("origin") or "", "def": d})
        # '책문'은 뜻이 5개이고 과거 과목 뜻이 5번째라(12-14 실제 응답) 8개까지 쓴다
        return ({"source": StdDict.SOURCE, "title": word, "text": "\n".join(defs[:8]), "senses": found[:8]}
                if defs else None)

    def lookup(self, word):
        key = self.key()
        if not key:
            self.why = "STDICT_API_KEY 없음"
            return None
        if word not in self._memo:
            try:
                self._memo[word] = self.parse(word, _stdict_query(key, word))
            except Exception as e:  # 시간 초과·키 오류 등: 이 단계만 건너뛴다(오류는 저장하지 않음)
                self.why = f"오류 {type(e).__name__}"
                return None
        return dict(self._memo[word]) if self._memo[word] else None


# N1(12-15 QA 재검사): 글 고치기 화면 메모봇이 논제 없이 시작돼 '음서가 뭐야?'에 淫書(음란한 책) 뜻으로 단정했다.
# 표준국어대사전에서 한자가 다른 뜻이 여럿 나오면 모델에게 고르게 하지 않고 코드가 답을 만든다:
#  논제와 겹치는 말이 있는 뜻 → 없으면 앱 주제(과거 시험·조선 등 옛 제도) 쪽 뜻을 먼저 한 문장으로,
#  다른 뜻은 한자와 함께 한 줄로 덧붙인다. 실마리가 하나도 없으면 한 뜻을 단정하지 않고 뜻 2~3개를 보인다.
APP_TOPIC = re.compile(r"고려|조선|신라|백제|고구려|삼국|시대|과거|벼슬|관리|관직|임금|왕|양반|선비|유학|성균관|향교|제도|나라")


def _words2(t):
    return {w[:2] for w in re.findall(r"[가-힣]{2,}", t or "")}


def _quote_josa(t):
    """'…'(이)라는: 따옴표 안 끝 글자 받침에 따라."""
    c = t.rstrip(". ")[-1:]
    return "이라는" if c and "가" <= c <= "힣" and (ord(c) - 0xAC00) % 28 else "라는"


def homonym_answer(word, senses, problem):
    """한자가 다른 뜻이 여럿인 낱말의 답(headline, body)."""
    pw = _words2(problem) - {"문제", "논술", "논하", "입장", "근거", "자신"}
    def score(s):
        return (2 * len(_words2(s["def"]) & pw), len(APP_TOPIC.findall(s["def"])))
    order = sorted(range(len(senses)), key=lambda i: (score(senses[i]), -i), reverse=True)
    show = lambda s: f"{s['origin']}: {s['def'].rstrip('.')}" if s["origin"] else s["def"].rstrip(".")
    if score(senses[order[0]]) == (0, 0):
        return (f"{_topic(word)} 뜻이 여러 개인 낱말이에요.",
                " ".join(f"{'①②③'[k]} {show(senses[i])}." for k, i in enumerate(order[:3])))
    top = senses[order[0]]
    d = top["def"].rstrip(".")
    head = f"{word}({top['origin']}){_topic(word)[len(word):]} '{d}'{_quote_josa(d)} 뜻이에요." if top["origin"] else \
        f"{_topic(word)} '{d}'{_quote_josa(d)} 뜻이에요."
    rest = [show(senses[i]) for i in order[1:3]]
    return head, ("다른 뜻으로 " + ", ".join(f"'{r}'" for r in rest) + "도 있어요.") if rest else ""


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


# 문서 전체 본문은 길어서 wiki_cache.json과 따로, 문서마다 파일 하나로 저장한다
WIKI_PAGES_DIR = Path(os.environ.get("MEMO_WIKI_PAGES") or HERE / "wiki_pages")
WIKI_SKIP = {"같이 보기", "함께 보기", "각주", "내용주", "참조주", "참고 문헌", "참고 자료", "외부 링크", "출처"}


def wiki_full(title):
    """문서 전체 본문(평문, 소제목은 '== … ==' 꼴). 실패하면 None."""
    path = WIKI_PAGES_DIR / (hashlib.md5(title.encode("utf8")).hexdigest() + ".json")
    try:
        return json.loads(path.read_text(encoding="utf8"))["text"]
    except (OSError, ValueError, KeyError):
        pass
    WIKI_STATUS["calls"] = WIKI_STATUS.get("calls", 0) + 1
    q = urllib.parse.urlencode({"action": "query", "format": "json", "formatversion": 2, "titles": title, "redirects": 1,
                                "prop": "extracts", "explaintext": 1, "exsectionformat": "wiki"})
    req = urllib.request.Request("https://ko.wikipedia.org/w/api.php?" + q,
                                 headers={"User-Agent": WIKI_UA, "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as r:
            text = json.loads(r.read().decode("utf8"))["query"]["pages"][0].get("extract") or ""
    except Exception as e:
        WIKI_STATUS["last"] = "rate_limited" if getattr(e, "code", None) == 429 else f"error {type(e).__name__}"
        return None
    WIKI_PAGES_DIR.mkdir(exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps({"title": title, "text": text}, ensure_ascii=False), encoding="utf8")
    os.replace(tmp, path)
    return text


def _trim_paragraph(p, keys, size=700):
    """긴 문단은 핵심어가 든 문장과 그 앞뒤 문장만 남긴다."""
    if len(p) <= size:
        return p
    ss = re.split(r"(?<=[.!?])\s+", p)
    hit = [i for i, s in enumerate(ss) if any(k in s for k in keys)] or [0]
    out, n = [], 0
    for i in sorted({j for i in hit for j in (i - 1, i, i + 1) if 0 <= j < len(ss)}):
        if n + len(ss[i]) > size and out:
            break
        out.append(ss[i]); n += len(ss[i])
    return " ".join(out)[:size * 2]


def wiki_paragraphs(text, title, keys, top=4, size=2400):
    """본문에서 핵심어가 들어간 문단을 고른다(첫 부분은 이미 근거에 있으니 뺌). 핵심어를 여러 개 담은 문단,
    그 문서에서 드문 핵심어('시험'보다 '시험장')가 든 문단, 문서 이름과 핵심어가 한 문장에 같이 나오는 문단,
    소제목에 핵심어가 있는 문단을 먼저 고르고, 원래 순서로 돌려준다."""
    weight = {k: 3 / (1 + math.log(max(text.count(k), 1))) for k in keys}
    name = _norm(re.sub(r"\s*\(.*\)$", "", title))
    head, skip, rows = "", False, []
    for i, line in enumerate(text.split("\n")):
        line = line.strip()
        m = re.match(r"^(=+)\s*(.+?)\s*=+$", line)
        if m:
            head = m.group(2)
            if len(m.group(1)) == 2 or head in WIKI_SKIP:
                skip = head in WIKI_SKIP
            continue
        if not head or skip or len(line) < 20:
            continue
        inp, inh = [k for k in keys if k in line], [k for k in keys if k in head]
        if not inp and not inh:
            continue
        near = any(name in _norm(s) and any(k in s for k in keys) for s in re.split(r"(?<=[.!?])\s+", line))
        score = sum(weight[k] for k in set(inp + inh)) + (1 if inh else 0) + (1 if near else 0) + 0.3 * min(sum(line.count(k) for k in inp), 4)
        rows.append((score, i, head, _trim_paragraph(line, keys)))
    out, n = [], 0
    for _, i, h, p in sorted(rows, key=lambda r: (-r[0], r[1]))[:top]:
        if n + len(p) <= size or not out:
            out.append((i, h, p)); n += len(p)
    return [f"[{h}] {p}" for _, h, p in sorted(out)]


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
        self.stdict = StdDict()
        self.claude = ClaudeFallback()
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
        # 세션 id는 앱이 "학생ID:source:topic.id"로 만든다 → 앞부분이 학생 ID(Claude 하루 10회 제한에 씀)
        r = self.answer(question, st["problem"], student=session_id.split(":")[0])
        print(f"[메모봇] {question!r} → {r['type']}/{r.get('source') or r.get('kind') or '-'} "
              f"{r['meta']['seconds']}초 | " + " → ".join(r["meta"]["steps"]), flush=True)
        if r["type"] == "answer":
            st["memos"].append({"q": question, "headline": r["headline"], "body": r["body"], "source": r["source"],
                                "at": time.time()})
        # 횟수는 답을 낸 뒤에 센다. 거절(대필·채점 요청 등)은 세지 않는다(B6, 12-14 앱 QA: 거절 2번이 5회에서 빠져 답은 3개뿐).
        # 찾지 못함(not_found)은 실제로 찾아본 질문이라 센다.
        if r["type"] != "refuse":
            st["count"] += 1
        st["log"].append({"q": question, "type": r["type"]})
        r["remaining"] = None if lim is None else lim - st["count"]
        return r

    def _relevant(self, e, t, q, problem="", fact=False):
        in_topic = _norm(t) in _norm(problem)
        if fact and not (in_topic and _norm(re.sub(r"\s*\(.*\)$", "", e["title"])) == _norm(t)):
            v = self._chat(RELEVANT_FACT_SYS, f"[학생 질문] {q}\n\n[문서] {e['title']}\n{e['text']}", 4)
            if not v.strip().startswith("아니"):
                return True
            if _norm(e["title"]) != _norm(t):
                return False  # 제목이 물은 낱말과 같으면 아래 낱말 확인으로 한 번 더 본다
        v = self._chat(RELEVANT_TOPIC_SYS if in_topic else RELEVANT_SYS,
                       (f"[지금 논제]\n{problem}\n\n" if in_topic else "") + f"[학생 질문] {q}\n\n[물은 낱말] {t}\n\n"
                                     f"[찾은 내용] ({e['source']}: {e['title']})\n{e['text']}", 4)
        return not v.strip().startswith("아니")

    @staticmethod
    def _add_paragraphs(e, q):
        """근거 글에 본문의 핵심어 문단을 붙인다. 반환: (핵심어, 붙인 문단 수)"""
        keys = question_keys(q, e["title"])
        ps = wiki_paragraphs(wiki_full(e["title"]) or "", e["title"], keys) if keys else []
        if ps:
            e["text"] += "\n" + "\n".join(ps)
        return keys, len(ps)

    def _find(self, t, q, problem, meta, is_alt=False, use_dict=True, max_checks=7):  # 4개로는 '부'→'부 (문학)'까지 못 감(12-09)
        """낱말 하나의 근거: 국어사전(낱말 질문일 때만, 정확히 같은 낱말) → 위키백과 후보(wiki_candidates 순서).
        근거 확인은 최대 max_checks번. 사실 질문은 고른 문서의 본문에서 핵심어가 든 문단도 붙인다."""
        checks, steps = 0, meta["steps"]
        if not use_dict:
            steps.append(f"사전({t}): 건너뜀(사실 질문)")
        # 낱말 질문: 한국어기초사전 → 표준국어대사전(키가 있을 때) → 위키백과
        for name, tool, status in ((("사전", self.dict, "dict"), ("표준국어대사전", self.stdict, "stdict")) if use_dict else ()):
            e = tool.lookup(t)
            if not e:
                if status == "stdict" and not tool.key():
                    continue  # 키 없음: 예전과 같이 기록 없이 건너뜀
                meta["lookup"].append({"term": t, "alt": is_alt, "status": f"{status}:none"})
                steps.append(f"{name}({t}): 없음" + (f"({tool.why})" if status == "stdict" and tool.why else ""))
                continue
            checks += 1
            e["relevant"] = self._relevant(e, t, q, problem)
            meta["lookup"].append({"term": t, "alt": is_alt, "status": status, "relevant": e["relevant"]})
            meta["evidence"].append({k: e.get(k) for k in ("source", "title", "relevant")})
            steps.append(f"{name}({t}): {'찾음' if e['relevant'] else '다른 뜻'}")
            if e["relevant"]:
                return e
        WIKI_STATUS["last"] = ""
        n = 0
        for e in wiki_candidates(t):
            if use_dict and e["how"] != "title_paren" and _norm(e["title"]) != _norm(t) and _norm(e["title"]).startswith(_norm(t)):
                continue  # 낱말 질문에서 그 낱말로 시작하는 다른 낱말(책문 → 책문권·책문후시)은 근거로 쓰지 않는다
            n += 1
            if checks >= max_checks:
                break
            checks += 1
            e["relevant"] = self._relevant(e, t, q, problem, fact=not use_dict)
            meta["lookup"].append({"term": t, "alt": is_alt, "status": f"wiki:{e['how']}", "relevant": e["relevant"]})
            meta["evidence"].append({k: e.get(k) for k in ("source", "title", "url", "relevant")})
            if e["relevant"]:
                keys, np = ([], 0) if use_dict else self._add_paragraphs(e, q)
                meta["evidence"][-1].update(keys=keys, paragraphs=np)
                steps.append(f"위키({t}): '{e['title']}' 첫 부분" + (f" + 본문 {np}문단(핵심어 {'·'.join(keys)})" if keys else ""))
                return e
            if not use_dict and self.maybe is None:
                self.maybe = e
        if not n:
            meta["lookup"].append({"term": t, "alt": is_alt, "status": f"wiki:{WIKI_STATUS['last'] or 'none'}"})
        steps.append(f"위키({t}): " + (f"후보 {n}개 모두 다른 대상" if n else (WIKI_STATUS["last"] or "없음")))
        return None

    def _ask_claude(self, q, problem, ev, student, meta, t0):
        """사전·위키백과로 답하지 못한 배경지식 질문. 찾은 위키백과 글이 있으면 같이 넘긴다."""
        if not ev and self.maybe:  # 사실 질문인데 확인을 통과한 문서가 없으면, 맨 먼저 찾은 문서라도 참고로 넘긴다
            self._add_paragraphs(self.maybe, q)
            # 물은 것이 없는 글은 Claude도 끌려가므로 뺀다(선비의 '운동'을 '한국의 역사' 글과 함께 물으면 8번 모두 정치 운동으로, 글 없이는 8번 모두 활쏘기로 답함 12-14)
            if not missing_word(q, [f"{self.maybe['title']}\n{self.maybe['text']}"]):
                ev = [self.maybe]
        wiki = "\n\n".join(f"({e['title']})\n{e['text']}" for e in ev if e["source"] == "위키백과")
        terms = meta["terms"]
        by_topic = not terms or any(_norm(t) in _norm(problem) for t in terms)
        try:
            r = self.claude.ask(q, problem, wiki, student, by_topic)
        except Exception as e:  # 예상 못 한 오류(오래된 SDK, 횟수 파일 쓰기 실패 등)도 "찾지 못했어요"로 끝내고 서버 오류를 내지 않는다
            r = {"status": "error", "error": f"예상 못 한 오류 {type(e).__name__}"}  # 응답에도 실리므로 종류만 적는다
        meta["claude"] = {k: v for k, v in r.items() if k != "text"}
        meta["steps"].append(f"Claude({'위키 ' + ', '.join(e['title'] for e in ev) + ' 같이 넘김' if wiki else '넘긴 글 없음'}): {r['status']}"
                             + ("(저장한 답, 다시 부르지 않음)" if r.get("saved") else "") + (f"({r['error']})" if r.get("error") else ""))
        if r["status"] == "answer":
            head, _, body = r["text"].partition(". ")
            return self._out("answer", r["text"], headline=head + ("." if body else ""), body=body, source=CLAUDE_SOURCE,
                             links=[], meta=meta, t0=t0)
        if r["status"] == "refuse":
            return self._out("refuse", REFUSE["기타"], kind="기타", meta=meta, t0=t0)
        return self._out("not_found", NOT_FOUND, meta=meta, t0=t0)

    # ---- 한 질문 처리(세션 없이도 호출 가능, 시험에서 씀) ----
    def answer(self, question, problem="", student=None):
        t0, meta = time.time(), {"steps": []}
        self.maybe = None  # 이번 질문에서 근거 확인을 통과하지 못한 첫 위키백과 문서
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
        if kind in ("글쓰기방법", "글구조", "맞춤법단어확인") and not meta["rule"] and word_question(q, terms):
            kind, meta["word_form"] = "배경지식", True  # "첨삭이 무슨 뜻이야?"처럼 낱말 뜻만 묻는데 모델이 글쓰기 질문으로 본 경우
        if kind == "배경지식" and EVAL_Q.search(q):
            kind, meta["eval_form"] = "글쓰기방법", True
        meta["steps"].append(f"분류: {kind}" + ("(규칙)" if meta["rule"] else ""))
        if kind != "배경지식":
            return self._out("refuse", REFUSE[kind], kind=kind, meta=meta, t0=t0)
        word = word_question(q, terms)  # 낱말 뜻을 묻는 질문일 때만 사전을 쓴다
        if word and _norm(word) not in {_norm(t) for t in terms}:
            terms = [word] + terms[:1]
        meta["terms"], meta["word_question"] = terms, bool(word)
        t1 = time.time()
        # 낱말마다 (낱말 질문이면 국어사전 →) 위키백과 후보들. 같은 이름의 다른 대상(예: 과거 시험 '책문'과 철조망 문 '책문')은 뺀다.
        # 낱말로 하나도 못 찾으면 모델이 적은 정식 이름(alt)으로 한 번 더 찾는다(예: '1862년 민란' → '임술 농민 봉기')
        meta["lookup"], meta["evidence"], meta["alt"] = [], [], alt
        ev = []
        for t in terms:
            if any(_norm(t) in _norm(e["text"]) for e in ev):
                continue  # 앞 낱말의 근거에 이미 나온다(예: '발해' 문서의 '멸망' 문단) → 따로 찾지 않음
            e = self._find(t, q, problem, meta, use_dict=bool(word))
            if e:
                ev.append(e)
        if not ev:
            ev = [e for e in (self._find(t, q, problem, meta, is_alt=True, use_dict=bool(word)) for t in alt) if e][:1]
        meta["lookup_sec"] = round(time.time() - t1, 2)
        if not ev:
            return self._ask_claude(q, problem, ev, student, meta, t0)
        sv = ev[0].get("senses") or []
        if word and len(ev) == 1 and ev[0]["source"] == StdDict.SOURCE and len({s["origin"] for s in sv}) >= 2:
            head, body = homonym_answer(word, sv, problem)
            meta["steps"].append("표준국어대사전 뜻이 여럿: 코드로 답(논제·앱 주제 쪽 뜻 먼저, 다른 뜻 덧붙임)")
            return self._out("answer", (head + " " + body).strip(), headline=head, body=body, source=StdDict.SOURCE,
                             links=[], meta=meta, t0=t0)
        evtxt = "\n\n".join(f"({e['source']}: {e['title']})\n{e['text']}" for e in ev)
        miss = [] if word else [w for w in re.findall(r"점수|감점|채점|만점", q) if w not in evtxt]
        if miss:  # 찾은 글에 점수 이야기가 없으면 A.X가 "감점되지 않았다"처럼 지어낸다(12-14 확인) → 바로 Claude로
            meta["steps"].append(f"A.X 건너뜀: 찾은 글에 '{miss[0]}' 이야기가 없음")
            return self._ask_claude(q, problem, ev, student, meta, t0)
        lack = None if word else missing_word(q, [f"{e['title']}\n{e['text']}" for e in ev])
        if lack:  # 물은 것이 없는 글이면 A.X를 건너뛰고, Claude도 그 글에 끌려가므로(12-14 확인) 글은 넘기지 않는다
            meta["steps"].append(f"A.X 건너뜀: 물은 '{lack}' 이야기가 없는 글")
            self.maybe = None
            return self._ask_claude(q, problem, [], student, meta, t0)
        raw = self._chat(ANSWER_SYS, f"[지금 논제]\n{problem}\n\n[찾은 내용]\n{evtxt}\n\n[학생 질문] {q}", 220)
        meta["answer_raw"] = raw
        if "NOT_FOUND" in raw or not raw:
            meta["steps"].append("A.X 답: 찾은 글로는 답할 수 없음")
            return self._ask_claude(q, problem, ev, student, meta, t0)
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
            meta["steps"].append("A.X 답: 출력 검사에서 모두 지워짐")
            return self._ask_claude(q, problem, ev, student, meta, t0)
        if made_up(text, q, evtxt):
            meta["steps"].append("A.X 답: 근거 글에 없는 내용이라 버림")
            return self._ask_claude(q, problem, ev, student, meta, t0)
        meta["steps"].append("A.X 답: 근거 안에서 답함")
        ss = _sentences(text)
        if dropped and re.match(r"(그|그녀|이|이것|이들)(는|은|이) ", ss[0]):
            # 첫 문장이 빠져 "그는 …"으로 시작하면 주어를 물은 낱말로 바꾼다
            ss[0] = re.sub(r"^(그|그녀|이|이것|이들)(는|은|이) ", _topic(terms[0]) + " ", ss[0])
            text = " ".join(ss)
        source = ("위키백과" if any(e["source"] == "위키백과" for e in ev)
                  else StdDict.SOURCE if any(e["source"] == StdDict.SOURCE for e in ev) else "국어사전")
        return self._out("answer", text, headline=ss[0], body=" ".join(ss[1:]), source=source,
                         links=[e.get("url") for e in ev if e.get("url")], meta=meta, t0=t0)

    @staticmethod
    def _out(typ, text, meta, t0, **kw):
        meta["seconds"] = round(time.time() - t0, 2)
        d = {"type": typ, "text": text}
        d.update(kw)
        d["meta"] = meta
        return d
