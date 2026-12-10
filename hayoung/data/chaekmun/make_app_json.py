"""책문 72문항 원본(chaekmun_typed.json) → 앱용 chaekmun_app.json.

앱 app/src/data/sample.ts의 WEEKLY_CHAEKMUN 목업과 같은 모양(필드 이름·구조)으로 만든다.
    { id, round, week, origin, text, length }   (Topic & { round, origin, week })

필드를 채우는 방법(원본 → 앱)
    id     : "CM-" + 두 자리 번호(no)                     예) no 1 → "CM-01" (원본 id P01과 번호가 같다)
    round  : no (1~72, 원본 순서)
    week   : 원본에 없어 빈 문자열 "" — 회차별 주차는 앱에서 일정에 맞춰 넣는다
    origin : citation 그대로                              예) "유집, [嚴科法之道], 『백석유고』 · 인조 초(1620년대) · 임금이 낸 문제와 그 답안"
    text   : problem.text("[제시문]\n…\n\n[문제]\n…") + " (800자 내외)"
             목업처럼 끝에 분량을 붙인다. 문제에 이미 "(800자 내외)"가 있으면(P10) 다시 붙이지 않는다.
    length : 원본에 권장 분량 필드가 없어 800. 문제 글에 "(N자 내외)"가 있으면 그 N(P10도 800)

사용: python make_app_json.py   (이 폴더에서, 표준 라이브러리만)
"""
import json, re
from pathlib import Path

HERE = Path(__file__).resolve().parent
SRC = HERE / "chaekmun_typed.json"
OUT = HERE / "chaekmun_app.json"
DEFAULT_LENGTH = 800
N_ITEMS = 72
LEN_RE = re.compile(r"\((\d+)자 내외\)")


def to_app(item):
    text = item["problem"]["text"].strip()
    m = LEN_RE.search(text)
    length = int(m.group(1)) if m else DEFAULT_LENGTH
    if not m:
        text = f"{text} ({length}자 내외)"
    return {
        "id": f"CM-{item['no']:02d}",
        "round": item["no"],
        "week": "",
        "origin": item["citation"],
        "text": text,
        "length": length,
    }


def main():
    items = json.loads(SRC.read_text(encoding="utf-8-sig"))["items"]
    assert len(items) == N_ITEMS, f"문항 수가 {N_ITEMS}개가 아님: {len(items)}"
    assert [x["no"] for x in items] == list(range(1, N_ITEMS + 1)), "no가 1~72 순서가 아님"
    app = [to_app(x) for x in items]
    OUT.write_text(json.dumps(app, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(f"{OUT.name}: {len(app)}문항, 분량 {sorted({a['length'] for a in app})}")


if __name__ == "__main__":
    main()
