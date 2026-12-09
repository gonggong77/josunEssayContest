# 훈장님 MLOps 명령 (수업 노트북 WSL Ubuntu에서: make -f hunjang.mk 도움말). Windows PowerShell에서는 README의 python 명령을 그대로 친다.
# 규칙: 타겟 이름은 한국어, 내부 식별자(레지스트리·이미지 이름)는 영문(hunjang).
SHELL := /bin/bash
.DEFAULT_GOAL := 도움말
PY ?= python
포트 ?= 8000
백엔드 ?= mock
이름표 ?=
승인 ?=
export MLFLOW_TRACKING_URI ?= http://localhost:5000

.PHONY: 도움말 설치 시험 골든셋 골든게이트 등록 별칭 판목록 판받기 서버 판서버 계보 학습데이터 학습

도움말: ## 이 목록
	@grep -E '^[^ ]+:.*## ' $(MAKEFILE_LIST) | sed 's/:.*## /\t/' | column -t -s $$'\t'

설치: ## 필요한 패키지 설치
	$(PY) -m pip install -r requirements.txt

시험: ## 단위·흐름 시험(목업 모델, GPU 없이)
	HUNJANG_BACKEND=mock $(PY) -m pytest -q tests

골든셋: ## 골든셋(평가 JSON 24개 + 기대 결과) 다시 만들기
	$(PY) mlops/make_goldenset.py

골든게이트: ## 골든셋으로 자동 체크 6종 + 말투 → MLflow 기록 (예: make 골든게이트 백엔드=ollama 이름표="프롬프트 v1")
	$(PY) mlops/eval_golden.py --backend $(백엔드) $(if $(이름표),--이름표 "$(이름표)")

등록: ## 초록불 실행 중 가장 좋은 것을 레지스트리(hunjang)에 올리기
	$(PY) mlops/register.py --올리기

별칭: ## champion 별칭 붙이기 (예: make 별칭 승인=현경)
	$(PY) mlops/register.py --별칭 champion --승인 "$(승인)"

판목록: ## 레지스트리 버전·별칭·승인 표
	$(PY) mlops/register.py --목록

판받기: ## champion 판(설정+프롬프트) 내려받기 → data/판/champion
	$(PY) mlops/register.py --내려받기 champion

서버: ## params.yaml 그대로 API 서버 띄우기 (http://localhost:8000/docs)
	HUNJANG_BACKEND=$(백엔드) $(PY) -m uvicorn api.app:app --host 0.0.0.0 --port $(포트)

판서버: ## 레지스트리 champion 판으로 API 서버 띄우기
	HUNJANG_PARAMS=data/판/champion/params.yaml $(PY) -m uvicorn api.app:app --host 0.0.0.0 --port $(포트)

계보: ## 떠 있는 서버의 판·실행·데이터·프롬프트·승인 번호
	$(PY) mlops/lineage.py --주소 http://localhost:$(포트)

학습데이터: ## 도구 호출 학습 데이터(훈장님 LoRA용) 만들기
	$(PY) mlops/make_sft_data.py --n 400

학습: ## (4090 서버에서) LoRA 학습. 노트북에서 ssh -R 5000:localhost:5000 로 접속한 창에서
	$(PY) mlops/train_lora.py --data data/sft/hunjang_tools_v1.jsonl --out out/hunjang-lora-v1
