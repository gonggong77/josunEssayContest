# 훈장님 에이전트 (조선논술대전 서당)

평가 LLM이 만든 평가 JSON을 읽고, 학생에게 부족한 항목을 가르치는 에이전트입니다. 앱(안드로이드)은 FastAPI 서버를 부릅니다(명세: [API.md](API.md)).

- **에이전트**: LangGraph `agent ⇄ tools` 고리. 흐름을 코드로 고정하지 않고 모델이 매 걸음 도구를 골라 부릅니다.
- **모델**: A.X 4.0 Light 하나 + 역할별 LoRA. 모델 호출부는 교체할 수 있습니다(`params.yaml`의 `모델.backend`).
  - `mock`: 규칙 기반 목업. GPU·인터넷 없이 흐름 전체가 돕니다(앱 개발, 시험용).
  - `ollama`: PC·노트북의 Ollama(구성 스승 노트북과 같은 `cookieshake/a.x-4.0-light-imatrix:q4_k_m`).
  - `openai`: 4090의 vLLM(OpenAI 호환) + 훈장님 LoRA 어댑터.
- **평가 LLM은 아직 없습니다.** 답안을 낼 때 평가 JSON을 비우면 목업 평가기(`hunjang/mock_evaluator.py`)가 규칙으로 점수를 매깁니다. 진짜 평가 JSON이 생기면 `POST /submissions`의 `eval_json`에 넣으면 됩니다.

## 빨리 해 보기 (Windows PowerShell, 이 폴더에서)

```powershell
cd D:\josunEssayContest\hyeonkyeong\hunjang
python -m pip install -r requirements.txt
$env:HUNJANG_BACKEND="mock"; python -m pytest -q tests        # 40개 시험(골든셋 24건 포함)
python -m uvicorn api.app:app --host 0.0.0.0 --port 8000        # 서버 → http://localhost:8000/docs
```
Ollama의 A.X로 돌리려면 `$env:HUNJANG_BACKEND="ollama"`를 붙여 서버를 켭니다(Ollama가 켜져 있어야 함). 같은 와이파이의 폰에서 부를 때는 PC의 IP(`ipconfig`)로 `http://<IP>:8000`.

## 수업 흐름(Q&A 확정 사항)

1. 답안(작성·촬영) → 평가 JSON → **그 뒤에** 훈장님 첫 등장(인사 + `diagnose`).
2. 1점 이하 항목마다 수업 한 번씩. 없으면 2점 이하 항목을 칩으로 보여 주고 학생이 고른 것만.
3. 스승 배정: 문법의 정확성·단어 사용의 적절성 → **표현 스승**(같은 모델이 페르소나·프롬프트를 바꿔 말하고, 맞춤법·사전 도구로 가르침. 앱에는 `speaker: expression`) / 문단 내 구조의 적절성·글 구조의 완결성 → 훈장님이 Claude Sonnet에게 시켜 학생 글을 **6유형**(요약·설명/비교·대조/원인·영향/비판·반박/문제 해결/주장·논증) 중 하나로 판정하고 그 유형 템플릿의 칸에 배치한 **도식 정답지**를 만들어 **구성 스승**(규칙 기반 퍼즐 수업)에 넘김. 정답지를 못 만들거나 판정 불가면 훈장님이 직접 / 원고지 → 자리만(준비 중이면 훈장님이 직접) / 나머지 7개 → **훈장님 직접**(평가 근거를 짚고 질문 하나 → 학생 답 → 짧은 피드백).
4. 스승 수업이 끝나면 항상 훈장님에게 돌아옵니다.
5. 모든 수업 뒤 글 고치기 권유(강제 X) → 고친 글 재평가 시 결과만 보여 주고 끝. 원본·수정본 모두 이력에 저장. 과거시험 답안은 서당에 못 가져감(403).

**가안으로 정한 것(바꿀 수 있음, `params.yaml` 진단)**
- 모든 항목이 3점이면 칭찬하고 수업 없이 마침(`모두_최상일_때`).
- 구성 스승 항목 둘이 함께 부족하면 도식 수업 한 번으로 둘 다 끝난 것으로 봄(`구성_항목_한번에`).
- 훈장님 직접 수업 방식(근거 짚기 → 질문 하나 → 피드백)은 프롬프트 `prompts/hunjang_v1.txt` 3번.

## 폴더

| 경로 | 내용 |
|---|---|
| `params.yaml` | 훈장님 "판" 설정 전부(모델, 프롬프트 판, 진단 기준, 도구, MLflow) |
| `prompts/hunjang_v1.txt`, `prompts/expression_v1.txt` | 훈장님·표현 스승 시스템 프롬프트(판 번호로 관리) |
| `hunjang/rubric.py` | 루브릭 11항목, 진단 규칙, 스승 배정 |
| `hunjang/tools.py` | 도구 13개(diagnose, call_expression_teacher, make_diagram_answer_key, call_structure_teacher, teach_content, complete_lesson, recommend_revision, report_reevaluation, spellcheck, dict_lookup …) |
| `hunjang/graph.py` | LangGraph 그래프 |
| `hunjang/llm.py` | 모델 호출부(mock / ollama / openai, native·prompted 도구 호출) |
| `hunjang/mock_policy.py` | 목업 모델(규칙을 지키는 본보기 훈장님. 학습 데이터 씨앗) |
| `hunjang/diagram_templates.py` | 도식 정답지 6유형 템플릿(칸·개수·이음 규칙), 정답지 검증, Claude 응답 JSON 스키마 |
| `hunjang/diagram_key.py`, `prompts/diagram_key_v1.txt` | 도식 정답지 생성: 훈장님 → Claude Sonnet(`params.yaml` `도식정답지`, 키 `.env`의 `CLAUDE_API_KEY`). 규칙에 어긋나면 문제 목록을 주고 다시 받음. 훈장님 모델이 mock이면 목업 |
| `hunjang/structure_teacher.py` | 구성 스승(이이 선생): 6유형 정답지로 하는 퍼즐 수업(힌트 4단계). 옛 `구성스승_도식수업.ipynb`의 수업 방식을 칸 체계로 옮김(노트북은 그대로 둠) |
| `hunjang/korean_tools.py` | 저장소 `tools/spellcheck.py`(바른 AI)·사전 캐시 재사용. 키·캐시가 없으면 목업 |
| `hunjang/service.py`, `hunjang/history.py` | 세션·도식 수업·답안 제출 이력(SQLite `data/hunjang.sqlite3`) |
| `api/app.py` | FastAPI 서버 |
| `mlops/` | 골든셋, 골든게이트, 등록, 계보, 학습 데이터, LoRA 학습 |
| `tests/` | pytest |

맞춤법 키: 저장소 루트 `.env`의 `SPELLCHECK_API_KEY`(기존 tools와 같음). 사전: `tools/krdict_cache.json`(있으면 사용).

## MLOps (수업 킷 '가장 짧은 길' 0 → 5 → 6 → 7 → 8 → 12)

수업 노트북(WSL, `~/mlops` 킷 MLflow `localhost:5000`)에서 `make -f hunjang.mk 도움말`로 볼 수 있습니다(원격 도구로는 Makefile 이름의 파일을 쓸 수 없어 이름을 hunjang.mk로 했습니다. 원하면 Makefile로 이름을 바꿔도 됩니다). PowerShell에서는 같은 python 명령을 칩니다.

| 걸음 | 명령 | 하는 일 |
|---|---|---|
| 0 정리 | `params.yaml`, `prompts/` | 설정·프롬프트를 코드 밖으로. 판 = 설정 + 프롬프트 + 어댑터 |
| 5 실험 | `python mlops/eval_golden.py --backend ollama --이름표 "v1 A.X q4"` | 골든셋 24건을 가상 학생과 끝까지 돌려 **자동 체크 6종**(진단 정확도, 스승 연결, 맞춤법 API 일치, 도식 정답지 형식, 표현 스승 페르소나, 수정 권유·재평가 흐름) + **말투 1~5**(휴리스틱, `--채점관 exaone3.5:2.4b`로 모델 채점 추가) → MLflow 실험 `hunjang-훈장님`. 통과율 80%·말투 3.5 이상이면 초록불 |
| 6 레지스트리 | `python mlops/register.py --올리기` → `--별칭 champion --승인 현경` | 초록불 판을 `hunjang`에 올리고 champion 별칭(승인자 기록) |
| 7 서빙 | `python mlops/register.py --내려받기 champion` → `HUNJANG_PARAMS=data/판/champion/params.yaml uvicorn api.app:app` | champion 판으로 서버. `/version`이 판 번호를 돌려줌 |
| 8 응답 시간 | `GET /metrics` (턴 지연 p50/p95), 골든게이트의 `턴_지연_p95_ms` | GPU 한 장이라 동시 요청 시 대기 확인 |
| 12 계보 | `python mlops/lineage.py` | ① 판 ② 실행 id ③ 골든셋/학습 데이터 해시 ④ 프롬프트·설정 해시 ⑤ 승인 |

**LoRA(도구 호출이 약할 때)**: `python mlops/make_sft_data.py --n 400`(본보기 훈장님의 대화를 걸음 단위 학습 예시로, 골든셋 글은 제외) → 4090에서 `python mlops/train_lora.py`(노트북에서 `ssh -R 5000:localhost:5000`로 접속해 MLflow 실시간 기록) → vLLM `--enable-lora --enable-auto-tool-choice --tool-call-parser hermes`로 서빙 → `eval_golden.py --backend openai --adapter <실행 id>` → 등록. 실행 방법은 `mlops/train_lora.py` 머리말.

## 확인한 것 / 못 한 것

- 확인: 목업 모델로 시험 40개 통과(골든셋 24건 자동 체크 6종 100%, 잘못된 모델을 체크가 잡는지, API 흐름, 과거시험 403, 가짜 Ollama/OpenAI 서버로 도구 호출 왕복 4가지 방식). MLflow 서버에 골든게이트 기록 → 등록 → champion → 내려받아 서버 기동까지 확인.
- 아직 못 함: **실제 A.X 4.0 Light로 돌리기**(클라우드 작업 환경에 GPU·Ollama가 없음). Ollama의 A.X 템플릿이 tools를 못 받으면 `모델.tool_mode: prompted`로 바꿉니다. `train_lora.py`는 4090에서 아직 돌려 보지 않았습니다(처음엔 `--max_steps 20`).
- 목업 평가기 점수는 진짜 평가가 아닙니다(흐름 확인용).
