"""v3 학습 데이터(Claude로 다듬은 것)를 v4 꼴로 바꾼다. Claude API를 다시 쓰지 않는다.

v4에서 달라진 것은 표현 스승이 맞춤법 오류를 가리키는 꼴뿐이다(hunjang/fill.py, prompts/expression_v4.txt).
  - spellcheck 결과의 오류마다 번호(1부터)를 붙인다.
  - 표현 스승 말의 「틀린 말」→「고친 말」을 [오류N]으로, 그 오류가 든 따옴표 인용 "…"을 [오류N 문장]으로 바꾼다.
    N은 그 말 바로 앞의 가장 최근 spellcheck 결과에서 origin·revised가 정확히 같은 오류의 번호다.
  - 시스템 프롬프트(표현 스승)와 도구 설명을 v4로 바꾼다. 훈장님 프롬프트는 v3과 v4가 같다.
쌍을 번호로 바꿀 수 없는 예시(가장 최근 검사 결과에 없는 쌍)는 버린다.
검사: 바꾼 말을 서버 채우기(fill)로 되돌렸을 때 원래 쌍이 그대로 나와야 한다.

  python mlops/convert_sft_v3_to_v4.py --inp data/sft/hunjang_tools_v3.jsonl --out data/sft/hunjang_tools_v4.jsonl
"""
import argparse
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from hunjang import config  # noqa: E402
from hunjang.fill import PAIR_RE, PLACE_RE, fill  # noqa: E402
from hunjang.tools import tool_specs  # noqa: E402

QUOTE_RE = re.compile(r'"([^"]+)"')


class Skip(Exception):
    pass


def _json(s):
    try:
        return json.loads(s)
    except Exception:  # noqa: BLE001
        return None


def convert_text(text, errs):
    """표현 스승 말 하나를 자리표시 꼴로. errs: 가장 최근 spellcheck 오류(번호 붙음). 바꿀 수 없으면 Skip."""
    if not PAIR_RE.search(text):
        return text
    num = {(e["origin"], e["revised"]): e["번호"] for e in errs or []}
    used = []

    def pair(m):
        n = num.get((m.group(1), m.group(2)))
        if n is None:
            raise Skip("쌍이 가장 최근 검사 결과에 없음")
        used.append(n)
        return f"[오류{n}]"

    out = PAIR_RE.sub(pair, text)
    by_n = {e["번호"]: e for e in errs}

    def quote(m):
        q = m.group(1)
        # 이 말에서 보여 준 오류를 먼저, 없으면 다른 오류 중 이 인용에 든 것
        for n in used + [e["번호"] for e in errs if e["번호"] not in used]:
            if by_n[n]["origin"] in q:
                return f"[오류{n} 문장]"
        return m.group(0)   # 오류와 상관없는 인용은 그대로

    return QUOTE_RE.sub(quote, out)


def convert(sample, prompts, specs, stats):
    msgs = sample["messages"]
    persona = sample["meta"]["persona"]
    out, errs, checked, essay = [], None, "", ""
    last_user, pending_target = "", {}
    for i, m in enumerate(msgs):
        m = dict(m)
        if i == 0 and m["role"] == "system" and persona == "expression":
            if not m["content"].startswith(prompts["v3"]):
                raise Skip("표현 스승 프롬프트가 v3과 다름")
            m["content"] = prompts["v4"] + m["content"][len(prompts["v3"]):]
        elif m["role"] == "user":
            if not m["content"].startswith("["):
                last_user = m["content"]
        elif m["role"] == "assistant":
            for c in m.get("tool_calls") or []:
                if c["function"]["name"] == "spellcheck":
                    pending_target = c["function"].get("arguments") or {}
            if m.get("content") and PAIR_RE.search(m["content"]):
                orig = m["content"]
                m["content"] = convert_text(orig, errs)
                # 되돌려 보기: 서버 채우기로 원래 쌍이 그대로 나오는가
                back, dropped = fill(m["content"], {"text": checked, "errors": errs})
                if dropped or PAIR_RE.findall(back) != PAIR_RE.findall(orig):
                    stats["되돌리기_다름"] += 1
                    raise Skip("되돌리기 결과가 원래 쌍과 다름")
                stats["바꾼_말"] += 1
        elif m["role"] == "tool":
            r = _json(m["content"])
            if m.get("name") == "call_expression_teacher" and isinstance(r, dict):
                essay = r.get("essay", essay)
            if m.get("name") == "spellcheck" and isinstance(r, dict) and "errors" in r:
                errs = [dict(e, 번호=k) for k, e in enumerate(r["errors"], 1)]
                r["errors"] = errs
                m["content"] = json.dumps(r, ensure_ascii=False, default=str)
                checked = last_user if pending_target.get("target") == "answer" else essay
        out.append(m)
    sample = dict(sample, messages=out, tools=specs[persona])
    last = out[-1]
    if last["role"] == "assistant" and PLACE_RE.search(last.get("content") or ""):
        stats["정답에_자리표시"] += 1
    return sample


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--inp", default=str(ROOT / "data" / "sft" / "hunjang_tools_v3.jsonl"))
    ap.add_argument("--out", default=str(ROOT / "data" / "sft" / "hunjang_tools_v4.jsonl"))
    a = ap.parse_args()
    prompts = {v: config.load_prompt("expression", v) for v in ("v3", "v4")}
    assert config.load_prompt("hunjang", "v3") == config.load_prompt("hunjang", "v4")
    specs = {p: tool_specs(p) for p in ("hunjang", "expression")}
    stats, skipped = Counter(), Counter()
    Path(a.out).parent.mkdir(parents=True, exist_ok=True)
    with open(a.inp, encoding="utf-8") as fi, open(a.out, "w", encoding="utf-8") as fo:
        for line in fi:
            stats["읽은_예시"] += 1
            try:
                s = convert(json.loads(line), prompts, specs, stats)
            except Skip as e:
                skipped[str(e)] += 1
                continue
            left = [m.get("content") or "" for m in s["messages"] if m["role"] == "assistant"]
            assert not any(PAIR_RE.search(t) for t in left), "바꾸지 못한 쌍이 남음"
            fo.write(json.dumps(s, ensure_ascii=False) + "\n")
            stats["쓴_예시"] += 1
    sha = hashlib.sha256(Path(a.out).read_bytes()).hexdigest()[:12]
    Path(a.out + ".sha").write_text(sha)
    info = dict(stats, 버린_예시=dict(skipped), sha=sha, 원본=Path(a.inp).name)
    json.dump(info, open(a.out + ".stats.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1)
    print(json.dumps(info, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
