"""떠 있는 훈장님(그림자 18000 또는 서비스 8000)이 진짜 모델로 도는지 — 돈 드는 호출 없이 본다.

  python 도구/연기시험.py --포트 18000

1) 평가 JSON을 넣은 제출(평가기·Claude·바른 API 안 부름) → 서당 수업 시작 → 학생 말 한 번 = 훈장님 LoRA(vLLM) 두 턴
2) 그 컨테이너 안에서 평가기를 직접: 점수 = josun-eval(vLLM), 설명·맞춤법 = 목업
학생 ID는 stu_smoke_<날짜>로 따로 쓴다(그림자는 이력 DB 복사본이라 진짜 이력에 섞이지 않음).
"""
import argparse
import json
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
예시 = json.loads((ROOT / "hyeonkyeong" / "평가JSON예시.json").read_text(encoding="utf-8"))
글 = ("나는 교복 자율화에 찬성한다. 교복은 학생의 개성을 막는다. 또한 교복은 값이 비싸서 가정에 부담이 된다. "
      "어떤 사람들은 교복이 학생들 사이의 차이를 줄여 준다고 말한다. 하지만 사복을 입어도 학교 규칙으로 지나친 옷차림은 막을 수 있다. "
      "그러므로 교복은 자율로 정해야 한다.")
논제 = "학교에서 교복을 꼭 입어야 하는가? 자신의 입장을 정하고 근거를 들어 논하시오."


def 부름(base, 경로, 몸=None, 시간=300):
    req = urllib.request.Request(base + 경로, data=json.dumps(몸).encode() if 몸 is not None else None,
                                 method="POST" if 몸 is not None else "GET", headers={"Content-Type": "application/json"})
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=시간) as r:
            return json.loads(r.read()), time.time() - t0
    except urllib.error.HTTPError as e:
        print(f"멈춤: {경로} → {e.code} {e.read()[:300].decode('utf8', 'replace')}")
        sys.exit(1)


def 말(turn):
    return " / ".join(f"[{m.get('speaker') or m.get('role')}] {(m.get('text') or '')[:70]}" for m in turn.get("messages", [])[-2:])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--주소", default="210.94.172.166")
    ap.add_argument("--포트", default="18000")
    ap.add_argument("--컨테이너", default="josun-shadow-hunjang-1")
    a = ap.parse_args()
    base = f"http://{a.주소}:{a.포트}"
    sid = f"stu_smoke_{time.strftime('%m%d_%H%M')}"
    sub, t = 부름(base, "/submissions", {"student_id": sid, "source": "seodang", "input_method": "typed",
                                         "topic": {"id": "smoke", "text": 논제}, "text": 글, "eval_json": 예시})
    print(f"1) 제출 {sub['submission_id']}  평가기 {sub.get('evaluator')}  {t:.1f}초")
    s, t = 부름(base, "/seodang/sessions", {"submission_id": sub["submission_id"]})
    print(f"2) 수업 시작 {s['session_id']}  {t:.1f}초  모드 {s.get('ui', {}).get('mode')}\n   {말(s)}")
    s2, t = 부름(base, f"/seodang/sessions/{s['session_id']}/messages", {"text": "잘 모르겠어요. 어디가 틀렸나요?"})
    print(f"3) 학생 말 → 훈장님  {t:.1f}초  모드 {s2.get('ui', {}).get('mode')}\n   {말(s2)}")
    입력 = json.dumps({"topic": 논제, "text": 글}, ensure_ascii=False)
    t0 = time.time()
    r = subprocess.run(["ssh", "ws6", f"docker exec -i -w /app/eval_llm/direct545/서빙 {a.컨테이너} "
                        "python -X utf8 평가기.py --점수 vllm --설명 mock --맞춤법 mock"],
                       input=입력, capture_output=True, text=True, timeout=600)
    if r.returncode:
        print(f"멈춤: 컨테이너 안 평가기 실패\n{r.stderr[-1500:]}")
        sys.exit(1)
    ev = json.loads(r.stdout)
    측정 = ev.get("측정조건", {})
    reg = 측정.get("레지스트리") or {}
    보정 = 측정.get("논제관련보정") or {}
    print(f"4) 컨테이너 안 평가기(점수 josun-eval, 설명·맞춤법 목업)  {time.time() - t0:.1f}초")
    print(f"   평가기 {측정.get('평가기')} | 레지스트리 {reg.get('name')}@{reg.get('alias')} 버전 {reg.get('version')} | 논제관련보정 기준: {보정.get('기준')}")
    print(f"   평가 JSON 칸: {sorted(ev)}")
    print("\n연기 시험 통과")
