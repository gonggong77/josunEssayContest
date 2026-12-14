"""서버 제출 평가 JSON(GET으로 받은 sub_*.json 폴더)을 새 평가기로 다시 돌린다: 점수·관련 판정은 vLLM(EVAL_LLM_URL), 설명·맞춤법은 목업(비용 없음).
사용: EVAL_LLM_URL=http://127.0.0.1:18002/v1 python -X utf8 검증_E2/3_서버제출_재현.py <sub 폴더>"""
import importlib.util
import json
import sys
from pathlib import Path

W = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location("평가기", W / "서빙/평가기.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
for f in sorted(Path(sys.argv[1]).glob("sub_*.json")):
    d = json.loads(f.read_text(encoding="utf-8")); old = {i["이름"]: i["score"] for i in d["eval_json"]["항목"]}
    ev = m.평가(d["topic_text"], d["text"], 설명="mock", 맞춤법="mock")
    new = {i["이름"]: i["score"] for i in ev["항목"]}
    b = ev["측정조건"]["논제관련보정"]
    diff = {k: f"{old[k]}→{new[k]}" for k in new if old[k] != new[k] and k != "문법의 정확성"}   # 문법은 맞춤법 목업이라 뺀다
    print(f.stem, "예확률", b.get("예확률"), "겹침", b.get("낱말겹침"), "해당" if b.get("해당") else "", "적용" if b["적용"] else "-", diff or "변화 없음", "|", d["topic_text"][:30].replace("\n", " "))
