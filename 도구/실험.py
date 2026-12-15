"""실험(주제 18): 훈장님 판에서 설정 하나만 바꿔 골든셋을 돌리고 MLflow에 실행 하나로 남긴다. make 실험 이름표=…
수업 킷 도구/실험.py를 우리 앱에 맞춤 — 학습 대신 '판(프롬프트·생성 설정) 바꾸기'가 실험이다(안내 8절 LLM 앱).

  make 실험 이름표="4비트 기준"                       champion 판 + 서비스 덮어쓰기 그대로
  make 실험 이름표="온도 0.1" 온도=0.1                설정 하나만 바꿈
  make 실험 이름표="프롬프트 v4" 프롬프트=v4
  make 실험 이름표="…" 정답지=claude                  도식 정답지를 Claude로(비용 듦). 기본은 목업(돈 안 듦)

- 모델은 4090 서비스의 vLLM(hunjang-lora, 본체 4비트)을 ssh 터널(노트북 18002 → 서버 127.0.0.1:8002)로 부른다.
- 기록은 노트북 MLflow(localhost:5000) 실험 'hunjang-훈장님'. 판·프롬프트·설정 해시, 골든셋 sha, 체크별 통과율, 말투, 턴 지연.
"""
import argparse
import os
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
HUNJANG = ROOT / "hyeonkyeong" / "hunjang"
판 = HUNJANG / "data" / "판" / "champion" / "params.yaml"
터널포트 = 18002


def 멈춤(말):
    print(f"\n멈춤: {말}", file=sys.stderr)
    sys.exit(2)


def 열림(포트):
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", 포트)) == 0


def 터널():
    """이미 열려 있으면 그대로 쓰고, 없으면 열어서 돌려준다(끝날 때 닫음)."""
    if 열림(터널포트):
        return None
    p = subprocess.Popen(["ssh", "-N", "-o", "ExitOnForwardFailure=yes", "-L", f"{터널포트}:127.0.0.1:8002", "ws6"])
    for _ in range(40):
        if 열림(터널포트):
            return p
        time.sleep(0.25)
    p.kill()
    멈춤("4090 vLLM으로 가는 ssh 터널을 열지 못했습니다. ssh ws6 가 되는지 보세요.")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--이름표", required=True)
    ap.add_argument("--온도", type=float)
    ap.add_argument("--최대토큰", type=int)
    ap.add_argument("--프롬프트")
    ap.add_argument("--정답지", choices=["mock", "claude"], default="mock")
    ap.add_argument("--평가설명", choices=["mock", "claude"], default="mock", help="claude면 평가 설명 Claude + 맞춤법 바른 API(비용)")
    ap.add_argument("--ids", help="G01,G05 처럼 일부만")
    ap.add_argument("--골든", help="골든셋 판(예: v2 → mlops/golden/golden_v2.json). 없으면 판의 params가 가리키는 것")
    a = ap.parse_args()
    if not 판.exists():
        멈춤("champion 판이 없습니다. make 판받기 를 먼저 치세요.")

    덮어쓰기 = yaml.safe_load((HUNJANG / "serving_4090.yaml").read_text(encoding="utf-8")) or {}
    덮어쓰기["모델.openai.url"] = f"http://127.0.0.1:{터널포트}/v1"
    덮어쓰기["도식정답지.backend"] = a.정답지
    # 골든 중 고친 글 재평가는 평가기를 부른다: 점수는 josun-eval(vLLM, 터널), 설명·맞춤법은 기본 목업(서비스 값 claude·api는 비용이 듦)
    덮어쓰기["평가.설명"] = a.평가설명
    덮어쓰기["평가.맞춤법"] = "api" if a.평가설명 == "claude" else "mock"
    if a.온도 is not None:
        덮어쓰기["모델.생성.temperature"] = a.온도
    if a.최대토큰:
        덮어쓰기["모델.생성.max_tokens"] = a.최대토큰
    if a.골든:   # 판에 남는 골든셋 이름도 같이 바꾼다(등록하면 계보 ③에 이 이름이 나온다)
        덮어쓰기["추적.골든셋"] = f"mlops/golden/golden_{a.골든}.json"
    with tempfile.NamedTemporaryFile("w", suffix="_실험.yaml", delete=False, encoding="utf-8") as f:
        yaml.safe_dump(덮어쓰기, f, allow_unicode=True)
        덮어쓰기파일 = f.name

    환경 = {**os.environ, "HUNJANG_PARAMS": str(판), "HUNJANG_OVERRIDES": 덮어쓰기파일,
           "EVAL_LLM_URL": f"http://127.0.0.1:{터널포트}/v1",
           "MLFLOW_TRACKING_URI": os.environ.get("MLFLOW_TRACKING_URI", "http://localhost:5000")}
    cmd = [sys.executable, "mlops/eval_golden.py", "--이름표", a.이름표]
    if a.프롬프트:
        cmd += ["--prompt", a.프롬프트]
    if a.ids:
        cmd += ["--ids", a.ids]
    if a.골든:
        cmd += ["--골든", str(HUNJANG / "mlops" / "golden" / f"golden_{a.골든}.json")]
    바뀐것 = {k: v for k, v in [("온도", a.온도), ("최대토큰", a.최대토큰), ("프롬프트", a.프롬프트)] if v is not None}
    print(f"실험 '{a.이름표}': champion 판 + serving_4090 + 바꾼 것 {바뀐것 or '없음'} · 도식 정답지 {a.정답지} · 평가 설명 {a.평가설명}")
    p = 터널()
    try:
        r = subprocess.run(cmd, cwd=HUNJANG, env=환경)
    finally:
        if p:
            p.terminate()
        os.unlink(덮어쓰기파일)
    print("\n표로 보기: make 실험목록")
    sys.exit(r.returncode)
