"""문제생성 LLM 서비스 연결: 요청 판단(judge) → 뉴스 검색(MCP) → 파인튜닝 모델 생성 → 검수 → 출처 붙이기.

흐름
 1) judge.py의 판단 프롬프트로 학생 요청을 판단(keyword, category, news, difficulty) + judge.apply_code_rules
 2) news가 true면 news_mcp_server.py의 search_news를 MCP로 호출(서버 .env의 POLICY_NEWS_KEY로 실시간 정책브리핑 뉴스, API가 실패하면 news_cache.json)
 3) 기사 제목·요약을 학습 형식(qg_format)대로 붙여 파인튜닝 모델을 부른다
 4) 출처(기사 제목·URL 등)는 모델이 아니라 코드가 붙인다(gen_data.respond와 같은 JSON 모양)
 5) 관련 기사로 2개를 못 채우면 "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요." + 일반 논제 2개

논제 검수(판정 기준): 답이 뻔하거나, 말이 안 되거나, 사실과 틀린 논제만 거른다. 끝맺음 꼴은 따지지 않는다.
 - 코드: topic_filters.check(v3, 형식·확인된 사실 오류·이전 결정) + awkward_issue(비유 겹침, 12-14) + 두 논제 중복
 - 모델: 어댑터를 끈 A.X에 세 기준만 물어 "뻔함/비문/사실오류"로 답한 논제를 뺀다

모델 적재(mode)
 - "adapter"(기본, 4060 8GB용): A.X 원본을 NF4로 한 번 올리고 LoRA 어댑터를 붙인다.
   판단·검수는 어댑터를 끄고(원본 그대로), 생성은 어댑터를 켜고 한다 → 7B 하나(약 5.5GB)로 전부 처리.
 - "merged": 병합·양자화 모델(merged_nf4) 하나로 판단·검수·생성을 모두 한다.
 - "vllm": 모델을 이 프로세스에 올리지 않고, vLLM(OpenAI 호환) 서버 하나에 원본 A.X + 어댑터 여럿을 올려 두고 HTTP로 부른다.
   생성은 어댑터 이름(QG_LORA_NAME, 기본 question-gen), 판단·검수는 원본 이름(VLLM_BASE_NAME, 기본 skt/A.X-4.0-Light).
   주소는 VLLM_URL(기본 http://127.0.0.1:8002/v1). 훈장님·평가 LLM과 같은 vLLM을 같이 써서 GPU에 원본이 한 번만 올라간다.

사용 예(서버):
    NEWS_OFFLINE=1 python ft/run_service_demo.py
"""
import contextlib, json, os, re, sys, time
from pathlib import Path

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(HERE)); sys.path.insert(0, str(ROOT))
import qg_format as F  # noqa: E402
import topic_filters as tf  # noqa: E402
import judge as J  # noqa: E402  (판단 프롬프트 prompts/judge.txt, parse, apply_code_rules)

BASE = "skt/A.X-4.0-Light"
FALLBACK_MSG = "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요."
INSTRUCTION = tf.DEFAULT_INSTR
# 청소년이 의견을 내기 어려운 행정·경제 기사(gen_data.ADMIN과 같은 기준) + 성인 중심 주제
ADMIN = re.compile(r"(부처|위원회 출범|자문기구|예산|세액|과징금|과태료|고시|입찰|담합|펀드|대출|수출|관세|재외공관|염전|증안|금융|공항|항만)")
VERIFY_SYS = ("당신은 청소년 논술 논제 검수자입니다. 아래 세 가지에 해당하는 논제만 거릅니다.\n"
              "- 뻔함: 누구나 같은 답을 해서 반대 입장을 쓸 수 없는 질문\n"
              "- 비문: 주어와 서술어가 맞지 않거나 뜻이 통하지 않는 문장\n"
              "- 사실오류: 사실과 틀린 전제를 깐 질문(예: 이미 시행된 제도를 새로 하자고 묻기)\n"
              "끝맺음 꼴(~해야 하는가?, ~인가?, ~할 수 있는가? 등)은 따지지 않습니다. 확실하지 않으면 \"통과\"입니다.\n"
              '각 번호에 "통과", "뻔함", "비문", "사실오류" 중 하나를 적은 JSON 하나만 출력합니다. 예: {"1": "통과", "2": "뻔함"}')


def vllm_chat(url, model, messages, max_tokens, temperature=0.0, top_p=1.0, timeout=300):
    """vLLM(OpenAI 호환) chat/completions 한 번. temperature 0이면 greedy(HF generate의 do_sample=False와 같음)."""
    import urllib.request
    body = {"model": model, "messages": messages, "max_tokens": max_tokens, "temperature": temperature}
    if temperature > 0:
        body["top_p"] = top_p
    req = urllib.request.Request(url.rstrip("/") + "/chat/completions", data=json.dumps(body).encode("utf-8"),
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return (json.loads(r.read())["choices"][0]["message"]["content"] or "").strip()


class QGService:
    def __init__(self, run_dir, news, mode="adapter"):
        """run_dir: runs/ax_qg_v1, news: 시작된 news_client.NewsMCP."""
        self.news, self.mode = news, mode
        self.log = []
        self.sessions = {}  # 학생별 대화 상태(student_id → state)
        if mode == "vllm":
            self.model = self.tok = None
            self.vllm_url = os.environ.get("VLLM_URL", "http://127.0.0.1:8002/v1")
            self.lora_name = os.environ.get("QG_LORA_NAME", "question-gen")
            self.base_name = os.environ.get("VLLM_BASE_NAME", BASE)
            self._use_base = False
            return
        run = Path(run_dir)
        bnb = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_quant_type="nf4", bnb_4bit_compute_dtype=torch.bfloat16,
                                 bnb_4bit_use_double_quant=True)
        if mode == "adapter":
            from peft import PeftModel
            self.tok = AutoTokenizer.from_pretrained(run / "adapter")
            base = AutoModelForCausalLM.from_pretrained(BASE, quantization_config=bnb, dtype=torch.bfloat16, device_map={"": 0})
            self.model = PeftModel.from_pretrained(base, run / "adapter").eval()
        else:  # merged_nf4는 저장할 때 이미 4비트
            self.tok = AutoTokenizer.from_pretrained(run / "merged_nf4")
            self.model = AutoModelForCausalLM.from_pretrained(run / "merged_nf4", device_map={"": 0}).eval()

    # ---------- 공통 ----------
    def _base(self):
        """판단·검수용: 어댑터를 끈 원본 A.X(merged 모드에서는 그대로)."""
        if self.mode == "vllm":
            return self._vllm_base_ctx()
        return self.model.disable_adapter() if self.mode == "adapter" else contextlib.nullcontext()

    @contextlib.contextmanager
    def _vllm_base_ctx(self):
        prev, self._use_base = self._use_base, True
        try:
            yield
        finally:
            self._use_base = prev

    def base_chat(self, messages, max_new_tokens, temperature=0.0, top_p=1.0):
        """어댑터 없는 원본 A.X로 답한다(vllm 모드). 메모봇이 같이 쓴다."""
        return vllm_chat(self.vllm_url, self.base_name, messages, max_new_tokens, temperature, top_p)

    @torch.no_grad()
    def _chat(self, messages, max_new_tokens, sample=False):
        if self.mode == "vllm":
            temp, top_p = (0.8, 0.95) if sample else (0.0, 1.0)
            name = self.base_name if self._use_base else self.lora_name
            return vllm_chat(self.vllm_url, name, messages, max_new_tokens, temp, top_p)
        text = self.tok.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        enc = self.tok(text, return_tensors="pt", add_special_tokens=False).to(self.model.device)
        kw = {"do_sample": True, "temperature": 0.8, "top_p": 0.95} if sample else {"do_sample": False}
        out = self.model.generate(**enc, max_new_tokens=max_new_tokens, pad_token_id=self.tok.pad_token_id,
                                  eos_token_id=self.tok.eos_token_id, **kw)
        return self.tok.decode(out[0, enc["input_ids"].shape[1]:], skip_special_tokens=True).strip()

    # ---------- 1) 요청 판단 ----------
    def judge(self, current, request, memo_keyword="", state=None):
        """state(학생별 대화 상태)가 있으면 [메모]로 같이 넘긴다. 프롬프트(prompts/judge.txt)는 그대로:
        모델은 이번 요청에 나온 주제만 keyword로 쓰고, 이어받기는 recommend의 코드가 한다."""
        memo = []
        if state and state.get("category"):
            memo.append(f"[메모] 직전 카테고리: {state['category']}")
        kw_prev = memo_keyword or (state or {}).get("keyword", "")
        if kw_prev:
            memo.append(f"[메모] 직전 키워드: {kw_prev}")
        if state and state.get("interests"):
            memo.append(f"[메모] 관심사: {', '.join(state['interests'])}")
        user = f"[현재 카테고리: {current}]\n" + "".join(m + "\n" for m in memo) + f"[요청] {request}"
        with self._base():
            raw = self._chat([{"role": "system", "content": J.SYSTEM}, {"role": "user", "content": user}], 180)
        p = J.parse(raw)
        res = J.apply_code_rules(p, current, request) if p else J.apply_code_rules({}, current, request)
        res["raw"] = raw
        return res

    # ---------- 3) 논제 생성(파인튜닝 모델) ----------
    def generate(self, category, keyword="", article=None, sample=False):
        a = article or {}
        raw = self._chat(F.messages(category, keyword, a.get("title", ""), a.get("summary", "")), 120, sample)
        return F.parse_answer(raw), raw

    # ---------- 검수 ----------
    def verify(self, questions):
        """[(논제, 탈락 이유 또는 None)]"""
        res = [(q, tf.check(q) or tf.awkward_issue(q)) for q in questions]  # 꼬인 문장은 빼고 _fill이 다시 뽑는다(U9)
        todo = [q for q, r in res if not r]
        if todo:
            body = "\n".join(f"{i + 1}. {q}" for i, q in enumerate(todo))
            with self._base():
                raw = self._chat([{"role": "system", "content": VERIFY_SYS}, {"role": "user", "content": body}], 60)
            v = J.parse(raw) or {}
            verdict = {q: str(v.get(str(i + 1), "통과")) for i, q in enumerate(todo)}
            res = [(q, r or (None if verdict[q].startswith("통과") else verdict[q])) for q, r in res]
        return res

    def _fill(self, category, keyword, article, need, have, tries=2, shown=()):
        """need개까지 검수를 통과하고 have·서로·이미 보여 준 논제(shown)와 겹치지 않는 논제를 모은다.
        이미 보여 준 논제가 있으면 같은 입력의 greedy 출력이 그대로 겹치므로 시도를 늘리고 2회째부터 샘플링."""
        got, trace = [], []
        ig = tf._stems(keyword)  # 같은 키워드를 이어받으면 키워드 낱말은 겹치는 게 당연 → 나머지 낱말로 비교
        tries = tries + 3 if shown else tries
        for t in range(tries):
            qs, raw = self.generate(category, keyword, article, sample=t > 0)
            for q, why in self.verify(qs):
                # 한 번에 주는 두 논제 사이: 키워드 낱말을 뺀 나머지가 절반 이상 겹치면(예: 둘 다 "시청 시간 제한") 다시 만든다
                dup = any(tf.too_similar(q, x, 0.5, ignore=ig) or q.replace(" ", "") == x.replace(" ", "") for x in have + got)
                seen = not dup and any(q.replace(" ", "") == x.replace(" ", "") or tf.too_similar(q, x, 0.5, ignore=ig)
                                       for x in shown)
                trace.append({"q": q, "drop": why or ("중복" if dup else "이미 보여 준 논제와 겹침" if seen else None)})
                dup = dup or seen
                if not why and not dup and len(got) < need:
                    got.append(q)
            if len(got) >= need:
                break
        return got, trace

    # ---------- 2) 뉴스 고르기 ----------
    @staticmethod
    def relevant(articles, keyword):
        out = []
        theme = tf._stems(keyword) if keyword else set()
        for a in articles:
            if ADMIN.search(a["title"]) or tf.ADULT.search(a["title"]):
                continue
            # 키워드 낱말이 2개 이상(한 낱말 키워드면 그 낱말) 기사에 있어야 관련 기사로 본다.
            # (낱말 하나만 보면 '우주 탐사' 요청에 '…SMR·양자·우주 등 7대 프로젝트'를 나열만 한 기사가 걸림)
            if theme and len(theme & tf._stems(a["title"] + " " + a["summary"])) < min(2, len(theme)):
                continue
            out.append(a)
        return out

    # ---------- 전체 ----------
    # ---------- 학생별 대화 상태(멀티턴 기억) ----------
    def state(self, student_id):
        """최근 카테고리·키워드·관심사(키워드 이력, 최근 것 먼저)·이미 보여 준 논제. 서버 메모리에만 둔다."""
        return self.sessions.setdefault(student_id, {"category": "", "keyword": "", "interests": [], "shown": []})

    def reset(self, student_id):
        self.sessions.pop(student_id, None)

    def _remember(self, st, cat, kw, topics):
        st["category"] = cat
        if kw:
            st["keyword"] = kw
            st["interests"] = ([kw] + [x for x in st["interests"] if x != kw])[:5]
        st["shown"] += topics

    # ---------- 전체 ----------
    async def recommend(self, current, request, memo_keyword="", max_articles=3, student_id=None):
        """student_id를 주면 그 학생의 대화 상태를 judge에 넘기고, 이어받기·중복 회피·상태 갱신을 한다."""
        t0 = time.time()
        st = self.state(student_id) if student_id is not None else None
        j = self.judge(current, request, memo_keyword, st)
        cat, kw = j["category"], j["keyword"]
        topics, sources, trace, searched, message = [], [], [], None, j["message"]
        shown = list(st["shown"]) if st else []
        # 이어받기: 같은 카테고리에서 이번 요청에 주제가 없으면("다른 거 줘") 앞의 키워드를 이어받는다.
        # 카테고리가 바뀌었는데 주제가 없으면("과학 논제도 받고 싶어요") 이어받지 않고 새 카테고리의 일반 논제.
        # 새 주제를 말하면(judge keyword가 있으면) 새 주제를 따른다. 이미 보여 준 논제 빼기는 어느 경우든 유지.
        inherited = ""
        if st and not kw and st["keyword"] and cat == st["category"]:
            kw = inherited = st["keyword"]
        memory_note = f"기억해요: {st['category']}에서 {inherited} 논제 요청" if inherited else ""
        if j["news"]:
            searched = await self.news.search(query=kw, category=cat, k=5)
            arts = self.relevant(searched.get("articles", []), kw)
            if inherited and not arts:
                # 이어받은 키워드로는 관련 최신 기사가 없음 → 이번 요청(최신 이슈) 그대로 카테고리 최신 기사로
                kw, inherited, memory_note = "", "", ""
                searched = await self.news.search(query="", category=cat, k=5)
                arts = self.relevant(searched.get("articles", []), "")
            for a in arts[:max_articles]:
                got, tr = self._fill(cat, kw, a, 2 - len(topics), topics, shown=shown)
                trace.append({"article": a["title"], "candidates": tr})
                if got:
                    topics += got
                    # 출처는 코드가 붙인다: 실제로 논제를 만든 기사만, 도구 결과 그대로
                    sources.append({"title": a["title"], "press": a["press"], "date": a["date"], "url": a["url"]})
                if len(topics) >= 2:
                    break
            if len(topics) < 2:  # 관련 기사로 2개를 못 채움 → 일반 논제 2개(뉴스 논제는 섞지 않음)
                topics, sources = [], []
                message = FALLBACK_MSG if not message else f"{message} {FALLBACK_MSG}"
        if not topics:
            got, tr = self._fill(cat, kw, None, 2, [], tries=4, shown=shown)
            trace.append({"article": None, "candidates": tr})
            topics = got
        if memory_note:
            message = f"{memory_note}. {message}".strip() if message else memory_note
        if st is not None:
            self._remember(st, cat, kw, topics[:2])
        resp = {"category": cat, "category_changed": j["changed"], "message": message,
                "topics": [{"question": q, "instruction": INSTRUCTION} for q in topics[:2]],
                "news_sources": sources}
        meta = {"judge": {k: j[k] for k in ("keyword", "category", "changed", "news", "difficulty", "everyday")},
                "news_query": {"query": kw, "category": cat} if j["news"] else None,
                "news_found": [a["title"] for a in (searched or {}).get("articles", [])], "trace": trace,
                "inherited_keyword": inherited, "state": ({k: list(v) if isinstance(v, list) else v for k, v in st.items()}
                                                          if st is not None else None),
                "seconds": round(time.time() - t0, 2)}
        return resp, meta
