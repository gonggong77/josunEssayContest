# 조선논술대전 MLOps — 내가 치는 명령은 전부 여기 있다.  (make 도움말)
# 규칙: 타겟 이름은 한국어, 내부 식별자(이미지·레지스트리·버킷 이름)는 영문(josun, hunjang).
# 수업 킷(~/mlops)의 Makefile 꼴을 따른다. 킷의 스택(MLflow·저장소·Prefect·Grafana)은 노트북에서, 서비스는 4090(ws6)에서 돈다.
SHELL := /bin/bash
.DEFAULT_GOAL := 도움말
PY := .venv/bin/python
서버 ?= ws6
서버주소 ?= 210.94.172.166
HUNJANG := hyeonkyeong/hunjang
export MLFLOW_TRACKING_URI ?= http://localhost:5000
export MLFLOW_S3_ENDPOINT_URL ?= http://localhost:9000
export AWS_ACCESS_KEY_ID ?= mlops
export AWS_SECRET_ACCESS_KEY ?= mlops2026
export PATH := $(HOME)/.local/bin:$(PATH)

포트 ?= 8000
서비스 ?= hunjang ai-server

.PHONY: 도움말 설치 시험 서버상태 판받기 빌드 그림자 그림자내리기 배포 롤백 배포기록 요청

도움말: ## 이 목록
	@echo "조선논술대전 MLOps — 쓸 수 있는 명령:"
	@LC_ALL=C grep -hE '^[^[:space:]:#=._A-Za-z]+:.*## ' Makefile | sed -E 's/^([^:]+):[^#]*## (.*)$$/\1\t\2/' | awk -F'\t' '{printf "  make %-10s %s\n", $$1, $$2}'

설치: ## 노트북 가상 환경(.venv) 만들기 — 훈장님 시험·MLflow·DVC용 (처음 한 번, 약 1GB)
	@test -x $(PY) || python3 -m venv .venv
	$(PY) -m pip install -q -r $(HUNJANG)/requirements.txt "dvc[s3]" boto3 prefect
	@echo "설치 끝: $(PY)"

시험: ## 훈장님 단위·흐름 시험 (목업 모델, GPU·서버 없이)
	@test -x $(PY) || { echo "가상 환경이 없습니다. make 설치 를 먼저 치세요."; exit 1; }
	cd $(HUNJANG) && HUNJANG_BACKEND=mock ../../$(PY) -m pytest -q tests

서버상태: ## 4090 서비스 세 개(8000 훈장님, 8001 AI 서버, 8002 vLLM)와 GPU 메모리 보기 (읽기만)
	@ssh $(서버) 'nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader; ss -ltnH | awk "{print \$$4}" | grep -E ":(8000|8001|8002|18000)$$" || true; docker ps --filter label=com.docker.compose.project=josun --format "{{.Names}}  {{.Image}}  {{.Status}}"'
	@curl -s -m5 http://$(서버주소):8000/version | python3 -c 'import sys,json; d=json.load(sys.stdin); r=d.get("registry") or {}; print("훈장님 8000:", r.get("name"), r.get("alias"), "버전", r.get("version"), "| 이미지", d.get("image_tag","(없음: nohup)"))' || echo "훈장님 8000 응답 없음"
	@curl -s -m5 http://$(서버주소):8001/health | python3 -c 'import sys,json; d=json.load(sys.stdin); print("AI 서버 8001:", {k:v.get("loaded") for k,v in d.get("models",{}).items()})' || echo "AI 서버 8001 응답 없음"

# ---------- ④ 모델 서빙 (주제 5~8, 20, 24) — 4090에 Docker Compose ----------
판받기: ## 레지스트리 hunjang@champion 판(설정+프롬프트) 받기 → hyeonkyeong/hunjang/data/판/champion
	cd $(HUNJANG) && ../../$(PY) mlops/register.py --내려받기 champion

빌드: ## 지금 커밋 + champion 판으로 서버에서 이미지 빌드 (태그 p<판버전>-<커밋>)
	$(PY) 도구/배포.py 빌드

그림자: ## 새 훈장님 이미지를 18000에 따로 띄워 시험 (서비스 8000은 그대로)  [태그=p3-xxxxxxx]
	$(PY) 도구/배포.py 그림자 $(if $(태그),--태그 $(태그))

그림자내리기: ## 18000 그림자 내리기
	$(PY) 도구/배포.py 그림자내리기

배포: ## 서비스 올리기/바꾸기  [태그=p3-xxxxxxx (없으면 지금 커밋)] [서비스="hunjang ai-server" | "vllm hunjang ai-server"]
	$(PY) 도구/배포.py 배포 --서비스 $(서비스) $(if $(태그),--태그 $(태그))

롤백: ## 배포기록의 바로 앞 태그로 되돌리기 (판까지)
	$(PY) 도구/배포.py 롤백

배포기록: ## 언제 어떤 태그·판을 올렸는지 표
	$(PY) 도구/배포.py 기록

요청: ## 훈장님 API에 판·상태·형식 검사(422) 요청  [포트=8000|18000]
	$(PY) 도구/요청.py --주소 $(서버주소) --포트 $(포트)

# ---------- 한 바퀴 (주제 25) ----------
계보: ## 떠 있는 훈장님의 대답 하나가 어느 판·실행·데이터·이미지·승인에서 왔는지 번호로  [포트=8000]
	@cd $(HUNJANG) && ../../$(PY) mlops/lineage.py --주소 http://$(서버주소):$(포트)
	@echo "⑦ 배포기록  $$(ssh $(서버) 'tail -1 ~/josun_deploy/배포기록.tsv' | tr '\t' ' ')"

# ---------- 응답 시간 (주제 21) ----------
동시 ?= 4
시간 ?= 30
요청부하: ## 훈장님 대화 턴을 동시에 보내 p50·p95 재기 (기본 그림자 18000, 돈 안 듦)  [동시=4 시간=30 부하포트=18000]
	$(PY) 도구/요청부하.py --주소 http://$(서버주소) --포트 $(or $(부하포트),18000) --동시 $(동시) --시간 $(시간)
