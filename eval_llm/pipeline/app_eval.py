"""앱(훈장님 서버)이 부르는 평가 실행기. 서버와 다른 프로세스로 돌아 문장 분리기·모듈 이름이 서로 섞이지 않는다.

사용:  python app_eval.py < 입력.json > 출력.json      (UTF-8)
  입력  {"task": 논제, "text": 답안(줄바꿈 = 문단), "model": Ollama 모델 이름, "cache_dir": 응답 캐시 폴더}
  출력  {"항목": {이름: 항목 결과}, "문장": [문장...], "문단수", "프롬프트버전", "호출", "초"}

문법의 정확성(맞춤법 API)과 사고의 창의성(코드 규칙)은 앱 서버가 따로 계산하므로 여기서는 건너뛴다
(파인튜닝 대상이 아니었다. README의 '항목별로 어떻게 쓰나' 참고).
"""
import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "eval_test"))
import pipeline_v7 as P  # noqa: E402


def _skipped(name, area):
    return lambda *a, **k: dict(이름=name, 영역=area, score=None, measured=False, 사유="앱 서버가 따로 계산")


P.item_grammar = _skipped("문법의 정확성", "표현")
P.item_creativity = _skipped("사고의 창의성", "내용")


def main():
    req = json.loads(sys.stdin.buffer.read().decode("utf8"))
    paragraphs = req["text"].split("\n")
    llm = P.LLM(req["cache_dir"], seed_base=0, model=req["model"])
    t0 = time.time()
    r = P.evaluate(dict(id="app", prompt=req["task"], paragraphs=paragraphs), llm)
    # evaluate()와 같은 규칙으로 문장 번호를 맞춘다(근거의 '문장' 번호가 이 목록의 번호다)
    text = "\n".join(paragraphs).replace(P.MARK, "")
    S = []
    for line in [l for l in text.split("\n") if l.strip()]:
        S += [s for s in P.split_sentences(line) if s.strip()]
    out = dict(항목=r["항목"], 문장=S, 문단수=r["문단수"], 프롬프트버전=P.PROMPT_VERSION, 호출=llm.calls,
              캐시=llm.cache_hits, 초=round(time.time() - t0, 1))
    sys.stdout.buffer.write(json.dumps(out, ensure_ascii=False).encode("utf8"))


if __name__ == "__main__":
    main()
