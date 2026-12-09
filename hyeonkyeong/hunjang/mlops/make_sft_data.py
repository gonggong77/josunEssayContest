"""도구 호출 학습 데이터 만들기(훈장님 LoRA용). Q12: 도구 호출이 약하면 훈장님 LoRA를 도구 호출 데이터로 학습한다.

본보기 훈장님(목업 정책 = 규칙을 지키는 훈장님)이 여러 상황에서 수업한 대화를 만들고, 에이전트 걸음마다
'그때까지의 대화 → 다음 말 + 도구 호출'을 학습 예시 하나로 쓴다. 형식은 HF chat template 의 tools 꼴(messages + tools)이라
A.X 4.0 Light(Qwen2.5 계열) 토크나이저의 apply_chat_template(messages, tools=...)에 그대로 들어간다.

골든셋 글은 쓰지 않는다(시험 문제를 학습에 넣지 않기). 글: 정답지_테스트셋 devset_v0.json(개발용 20편) + testset_v0 중 골든셋에 안 쓴 글.
말투 문장은 목업이 만든 틀이라 단조롭다. 이 데이터의 목적은 '언제 어떤 도구를 부르는가'이고, 말투는 프롬프트가 맡는다.

  python mlops/make_sft_data.py --n 400 --seed 1      → data/sft/hunjang_tools_v1.jsonl (+ 해시)
"""
import argparse
import hashlib
import json
import random
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "mlops"))
from golden_runner import run_case  # noqa: E402
from hunjang import config, mock_evaluator  # noqa: E402
from hunjang.graph import model_messages  # noqa: E402
from hunjang.rubric import ITEM_NAMES  # noqa: E402
from hunjang.service import Runtime  # noqa: E402
from hunjang.tools import tool_specs  # noqa: E402

TS = config.HK_DIR / "정답지_테스트셋"


def essays(exclude):
    out = []
    for f in ("devset_v0.json", "testset_v0.json"):
        p = TS / f
        if not p.exists():
            continue
        for it in json.load(open(p, encoding="utf-8"))["items"]:
            if it["id"] in exclude or len(it["input"]["문장"]) < 4:
                continue
            out.append(it)
    return out


def random_profile(rng):
    kind = rng.choices(["required", "choice", "perfect"], [0.7, 0.25, 0.05])[0]
    sc = {n: 3 for n in ITEM_NAMES}
    if kind == "required":
        for n in rng.sample(ITEM_NAMES, rng.randint(1, 4)):
            sc[n] = rng.choice([0, 1])
        for n in rng.sample(ITEM_NAMES, rng.randint(0, 3)):
            if sc[n] == 3:
                sc[n] = 2
    elif kind == "choice":
        for n in rng.sample(ITEM_NAMES, rng.randint(1, 5)):
            sc[n] = 2
    cands = [n for n, v in sc.items() if v == 2]
    script = {"structure": rng.choice(["solve", "give_up"]), "end": rng.choice(["revise", "leave"]),
              "choose": rng.sample(cands, rng.randint(0, len(cands))) if kind == "choice" else []}
    return sc, script


def to_hf(m):
    if m["role"] == "assistant":
        d = {"role": "assistant", "content": m.get("content") or ""}
        if m.get("tool_calls"):
            d["tool_calls"] = [{"type": "function", "function": {"name": c["name"], "arguments": c["arguments"]}} for c in m["tool_calls"]]
        return d
    if m["role"] == "tool":
        return {"role": "tool", "name": m.get("name"), "content": m["content"]}
    return {"role": m["role"], "content": m["content"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=300, help="만들 대화 수")
    ap.add_argument("--seed", type=int, default=1)
    ap.add_argument("--out", default=str(ROOT / "data" / "sft" / "hunjang_tools_v1.jsonl"))
    a = ap.parse_args()
    params = config.load_params(overrides={"모델.backend": "mock"})
    golden = json.load(open(ROOT / params["추적"]["골든셋"], encoding="utf-8"))
    ex = {c["essay_source"] for c in golden["cases"]}
    pool = essays(ex)
    if not pool:
        raise SystemExit("멈춤: 학습용 글이 없습니다(hyeonkyeong/정답지_테스트셋/devset_v0.json).")
    rng = random.Random(a.seed)
    rt = Runtime(params, db_path=":memory:")
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    n_ex = 0
    with open(a.out, "w", encoding="utf-8") as f:
        for k in range(a.n):
            it = rng.choice(pool)
            sc, script = random_profile(rng)
            topic = it["input"]["논제"].replace("\r", "")
            ev = mock_evaluator.evaluate(topic, it["text"])
            ev["답안"]["문장"] = it["input"]["문장"]
            for item in ev["항목"]:
                item["score"] = sc[item["이름"]]
            run = run_case(rt, {"eval_json": ev, "script": script})
            if run["error"]:
                continue
            st = run["state"]
            msgs = st["messages"]
            # 걸음마다 예시 하나: 그 걸음 때의 상태(_snap: phase·진행 중 수업·계획)로 시스템 프롬프트를 똑같이 다시 만든다
            for i, m in enumerate(msgs):
                if m["role"] != "assistant" or not (m.get("content") or m.get("tool_calls")):
                    continue
                persona = m.get("speaker", "hunjang")
                hist = dict(st, messages=msgs[:i], persona=persona, **(m.get("_snap") or {}))
                mm = model_messages(hist, params)
                sample = {"messages": [to_hf(x) for x in mm] + [to_hf(m)], "tools": tool_specs(persona),
                          "meta": {"conv": k, "essay": it["id"], "persona": persona}}
                f.write(json.dumps(sample, ensure_ascii=False) + "\n")
                n_ex += 1
    sha = hashlib.sha256(Path(a.out).read_bytes()).hexdigest()[:12]
    Path(a.out + ".sha").write_text(sha)
    print(f"대화 {a.n}개 → 학습 예시 {n_ex}개: {a.out} (sha {sha})")


if __name__ == "__main__":
    main()
