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

시험: ## 훈장님·평가기 시험 (목업 모델, GPU·서버·API 없이). make 빌드도 이것부터 돈다
	@test -x $(PY) || { echo "가상 환경이 없습니다. make 설치 를 먼저 치세요."; exit 1; }
	cd $(HUNJANG) && HUNJANG_BACKEND=mock ../../$(PY) -m pytest -q tests
	cd eval_llm/direct545/서빙 && ../../../$(PY) -m pytest -q -p no:cacheprovider test_평가기.py

서버상태: ## 4090 서비스 세 개(8000 훈장님, 8001 AI 서버, 8002 vLLM)와 GPU 메모리 보기 (읽기만)
	@ssh $(서버) 'nvidia-smi --query-gpu=memory.used,memory.total --format=csv,noheader; ss -ltnH | awk "{print \$$4}" | grep -E ":(8000|8001|8002|18000)$$" || true; docker ps --filter label=com.docker.compose.project=josun --format "{{.Names}}  {{.Image}}  {{.Status}}"'
	@curl -s -m5 http://$(서버주소):8000/version | python3 -c 'import sys,json; d=json.load(sys.stdin); r=d.get("registry") or {}; print("훈장님 8000:", r.get("name"), r.get("alias"), "버전", r.get("version"), "| 이미지", d.get("image_tag","(없음: nohup)"))' || echo "훈장님 8000 응답 없음"
	@curl -s -m5 http://$(서버주소):8001/health | python3 -c 'import sys,json; d=json.load(sys.stdin); print("AI 서버 8001:", {k:v.get("loaded") for k,v in d.get("models",{}).items()})' || echo "AI 서버 8001 응답 없음"

# ---------- ③ 실험·레지스트리 (주제 18~19) — 학습 대신 판(프롬프트·설정) 바꾸기, 골든셋으로 잰다 ----------
이름표 ?=
개수 ?= 10
실험: ## 골든셋으로 판 하나를 재서 MLflow에 기록 (4090 vLLM, 터널)  [이름표="…" 온도=0.1 프롬프트=v4 정답지=claude(비용)]
	@test -n "$(이름표)" || { echo "이름표가 필요합니다. 예: make 실험 이름표=\"온도 0.1\" 온도=0.1"; exit 2; }
	$(PY) 도구/실험.py --이름표 "$(이름표)" $(if $(온도),--온도 $(온도)) $(if $(프롬프트),--프롬프트 $(프롬프트)) $(if $(정답지),--정답지 $(정답지)) $(if $(평가설명),--평가설명 $(평가설명)) $(if $(ids),--ids $(ids)) $(if $(골든),--골든 $(골든))

실험목록: ## 골든게이트 실행을 최근 것부터 표로  [개수=10]
	@$(PY) 도구/실험목록.py --개수 $(개수)

등록: ## 초록불 실행을 레지스트리 hunjang에 새 버전으로. 실험 덮어쓰기는 champion 판 값으로 되돌림  [실행=0123abcd 남길=추적.골든셋]
	cd $(HUNJANG) && ../../$(PY) mlops/register.py --올리기 $(if $(실행),--실행 $(실행)) --기준판 data/판/champion/params.yaml $(if $(남길),--남길 $(남길))

견주기: ## 후보 실행을 지금 champion 실행과 나란히 보고 판정을 남김  [후보=0123abcd 기준=0]
	$(PY) 도구/견주기.py --후보 $(후보) $(if $(기준),--기준 $(기준))

승인: ## 견주기 통과한 버전을 내 이름으로 승인 → 승인기록.md + champion 별칭  [이름=현경 버전=4]
	$(PY) 도구/승인.py --이름 "$(이름)" --버전 $(버전)

별칭: ## (승인 없이) 버전에 champion 별칭 붙이기 — 보통은 make 승인  [버전=4 승인=이름]
	@test -n "$(승인)" || { echo "승인한 사람이 필요합니다. 예: make 별칭 버전=4 승인=현경"; exit 2; }
	cd $(HUNJANG) && ../../$(PY) mlops/register.py --별칭 champion $(if $(버전),--버전 $(버전)) --승인 "$(승인)"

모델목록: ## 레지스트리 hunjang 버전·별칭·승인 표
	cd $(HUNJANG) && ../../$(PY) mlops/register.py --목록

# ---------- ④ 모델 서빙 (주제 5~8, 20, 24) — 4090에 Docker Compose ----------
판받기: ## 레지스트리 hunjang@champion 판(설정+프롬프트) 받기 → hyeonkyeong/hunjang/data/판/champion
	cd $(HUNJANG) && ../../$(PY) mlops/register.py --내려받기 champion

빌드: 시험 ## 시험이 통과하면 지금 커밋 + champion 판으로 서버에서 이미지 빌드 (태그 p<판버전>-<커밋>)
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

# ---------- ⑤ 감시 (주제 22) ----------
재생: ## 앱 답안을 날마다 545 학습 글과 견줘 드리프트 점수·판정  [현재=2026-12 날짜=2026-12-14 기준=1.0 시험포함=1]
	$(PY) 감시/재생.py $(if $(현재),--현재 $(현재)) $(if $(날짜),--날짜 $(날짜)) $(if $(기준),--기준 $(기준)) $(if $(시험포함),--시험포함)

# ---------- 한 바퀴 (주제 25) ----------
계보: ## 떠 있는 훈장님의 대답 하나가 어느 판·실행·데이터·이미지·승인에서 왔는지 번호로  [포트=8000]
	@cd $(HUNJANG) && ../../$(PY) mlops/lineage.py --주소 http://$(서버주소):$(포트)
	@echo "⑦ 배포기록  $$(ssh $(서버) 'tail -1 ~/josun_deploy/배포기록.tsv' | tr '\t' ' ')"

# ---------- 응답 시간 (주제 21) ----------
동시 ?= 4
시간 ?= 30
요청부하: ## 훈장님 대화 턴을 동시에 보내 p50·p95 재기 (기본 그림자 18000, 돈 안 듦)  [동시=4 시간=30 부하포트=18000]
	$(PY) 도구/요청부하.py --주소 http://$(서버주소) --포트 $(or $(부하포트),18000) --동시 $(동시) --시간 $(시간)
