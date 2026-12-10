"""훈장님 LoRA 학습용 연습 글을 Claude로 짓는다(골든셋 글·논제와 겹치지 않게).

  python mlops/make_practice_essays.py --n 80      → mlops/학습데이터/연습글_v2.json (연습글_v1 24편 + 새 글)

글마다 일부러 약점을 넣는다(맞춤법·띄어쓰기 실수, 분량 부족·초과, 결론 빠짐, 근거 부족, 같은 낱말 되풀이).
몇 편은 OCR로 옮긴 손글씨처럼 띄어쓰기를 흐트러뜨린다(코드로 처리).
"""
import argparse
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))
from hunjang import config, evaljson  # noqa: E402
from sft_claude import Claude  # noqa: E402

DIR = ROOT / "mlops" / "학습데이터"
FLAWS = ["맞춤법·띄어쓰기 실수 3~5곳('할수', '몇일', '금새', '않되', '되어진다' 같은 흔한 실수)", "제시 분량보다 30% 이상 짧게",
         "제시 분량보다 30% 이상 길게", "결론 문장이 없음", "근거가 막연하고 예시가 없음", "같은 낱말을 여러 번 되풀이",
         "논제가 요구한 것 중 하나를 빠뜨림", "문장이 지나치게 길고 접속어가 없음", "약점이 거의 없는 잘 쓴 글"]
SYSTEM = """너는 한국 중고등학생의 논술 답안을 지어내는 사람이다. 학습용 연습 글이므로 실제 학생이 쓴 것처럼 자연스럽게, 수준과 문체를 다양하게 쓴다.
- 논제는 시사·사회·학교생활·과학기술·환경·윤리 등에서 고르고, 논제 끝에 '(600자 내외)'처럼 제시 분량을 적는다(400~1000자).
- 답안은 문장 목록으로 준다. 문장마다 마침표로 끝난다.
- 요청한 약점을 답안에 실제로 넣는다. 약점 설명은 답안에 쓰지 않는다.
- 아래 '쓰지 않을 논제'와 같은 주제는 피한다."""
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["essays"], "properties": {"essays": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["논제", "문장", "약점"],
    "properties": {"논제": {"type": "string"}, "문장": {"type": "array", "items": {"type": "string"}}, "약점": {"type": "string"}}}}}}


def ocr_noise(sents, rng):
    """손글씨 OCR처럼 띄어쓰기 몇 곳을 붙인다."""
    out = []
    for s in sents:
        words = s.split(" ")
        for _ in range(rng.randint(0, 2)):
            if len(words) > 2:
                k = rng.randrange(len(words) - 1)
                words[k:k + 2] = [words[k] + words[k + 1]]
        out.append(" ".join(words))
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=80, help="새로 지을 글 수")
    ap.add_argument("--batch", type=int, default=5)
    ap.add_argument("--seed", type=int, default=3)
    ap.add_argument("--out", default=str(DIR / "연습글_v2.json"))
    a = ap.parse_args()
    rng = random.Random(a.seed)
    params = config.load_params()
    golden = json.load(open(ROOT / params["추적"]["골든셋"], encoding="utf-8"))["cases"]
    avoid = sorted({evaljson.topic_text(c["eval_json"])[:60].replace("\n", " ") for c in golden})
    base = json.load(open(DIR / "연습글_v1.json", encoding="utf-8"))["items"]
    avoid += [it["input"]["논제"][:60] for it in base]
    claude = Claude(params, effort="low", max_tokens=16000)
    items = list(base)
    while len(items) - len(base) < a.n:
        flaws = [rng.choice(FLAWS) for _ in range(a.batch)]
        user = ("쓰지 않을 논제:\n" + "\n".join(f"- {t}" for t in avoid[-80:]) +
                f"\n\n논제와 답안 {a.batch}편을 지어라. 각 글의 약점: " + " / ".join(f"{i + 1}) {f}" for i, f in enumerate(flaws)))
        for e in claude.ask_json(SYSTEM, user, SCHEMA)["essays"]:
            sents = [s.strip() for s in e["문장"] if s.strip()]
            if len(sents) < 4:
                continue
            if rng.random() < 0.2:
                sents = ocr_noise(sents, rng)
            k = len(items) + 1
            items.append({"id": f"P{k:03d}", "input": {"논제": e["논제"], "문장": [{"i": i, "text": s} for i, s in enumerate(sents, 1)]},
                          "text": " ".join(sents), "약점": e["약점"]})
            avoid.append(e["논제"][:60])
        print(f"글 {len(items)}편", flush=True)
    json.dump({"version": "practice-v2", "설명": "훈장님 LoRA 학습용 연습 글(Claude가 지음, 골든셋과 무관). v1 24편 + 새 글.", "items": items},
              open(a.out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(f"저장: {a.out} ({len(items)}편)")


if __name__ == "__main__":
    main()
