# 따릉이 MLOps 스타터 킷 — 학생이 치는 명령은 전부 여기 있다.  (make 도움말)
# 규칙: 타겟 이름은 한국어, 내부 식별자(이미지·K8s 이름)는 영문.
# 활동 표시: 공개 타겟은 도구/표시.py로 감싸서 인프라 대시보드 그래프에 "언제부터 언제까지 무엇을 했나"를 색 띠로 남긴다.
#            실제 일은 같은 이름 앞에 _가 붙은 타겟이 한다(make _실험 처럼 직접 불러도 된다. 표시만 안 남는다).
SHELL := /bin/bash
.DEFAULT_GOAL := 도움말
COMPOSE_관측 := docker compose -f compose/관측.yml
COMPOSE_공용 := docker compose -f compose/공용.yml
COMPOSE_감시 := docker compose -f compose/감시.yml
COMPOSE_LLM  := docker compose -f compose/llm.yml
COMPOSE_파이프라인 := docker compose -f compose/파이프라인.yml
COMPOSE_GITEA := docker compose -f compose/gitea.yml
PY := python
REGISTRY := localhost:5005
이니셜 ?= $(shell cat .이니셜 2>/dev/null || echo me)
태그 ?= v1
포트 ?= 30696
이름 ?=
파일 ?= k8s/prod/bike-api.yaml
횟수 ?= 30
대시보드주소 := http://localhost:3000/d/infra

-include .env.local            # 강사 Mac 등 포트가 겹치는 PC용 (예: MLFLOW_PORT=5050). 학생 PC에는 없음
# WSL(NAT) 안에서 Windows 쪽 주소 = 기본 게이트웨이. 컨테이너가 Windows 센서에 닿을 때 쓴다(compose의 windows-host).
# WSL을 다시 켤 때마다 바뀌므로 make 시작마다 새로 찾는다. WSL이 아니면(강사 Mac) 비워 두고 compose가 host-gateway를 쓴다.
export WINDOWS_HOST_IP ?= $(shell grep -qi microsoft /proc/version 2>/dev/null && ip route show default 2>/dev/null | awk '/^default/ {print $$3; exit}')
export MLFLOW_PORT ?= 5000
export MLFLOW_TRACKING_URI ?= http://localhost:$(MLFLOW_PORT)
export MLFLOW_S3_ENDPOINT_URL ?= http://localhost:9000
export AWS_ACCESS_KEY_ID ?= mlops
export AWS_SECRET_ACCESS_KEY ?= mlops2026
# 셋째 날 도구(kind, kubectl, tofu, jq)는 sudo 없이 홈 폴더의 .local/bin에 설치한다(2026-11-10 강사 결정). 설치 직후의 창에서도 make가 찾게 한다.
export PATH := $(HOME)/.local/bin:$(PATH)

# $(call 표시하며,타겟,단계[,표시 이름])  단계: 인프라 | 데이터 보관 | 파이프라인 | 학습 | 서빙 | 감시·개선
표시하며 = @$(PY) 도구/표시.py --이름 "$(or $(3),$(1))" --단계 "$(2)" -- $(MAKE) --no-print-directory _$(1)

.PHONY: 도움말 시작 검사 정리 대시보드 표시 부하 웹서버 닫기 가상머신크기 복구 실습준비 클러스터 고장설계도 데이터작업 형식재기 파이프라인 실험 빌드 승인 요청 요청30 요청부하 동시요청 채점 재생 안전장치

도움말: ## 이 목록
	@echo "따릉이 MLOps 스타터 킷 — 쓸 수 있는 명령:"
	@LC_ALL=C grep -hE '^[^[:space:]:#=._A-Za-z]+:.*## ' Makefile | sed -E 's/^([^:]+):[^#]*## (.*)$$/\1\t\2/' | awk -F'\t' '{printf "  make %-10s %s\n", $$1, $$2}'

스택 ?= 관측
시작: ## 스택 띄우기  [스택=관측|레지스트리|공용|파이프라인|감시|llm|gitea|전부, 여럿은 "공용 llm"]  (관측은 늘 켠다. 레지스트리는 이미지 저장소만, 그 밖을 고르면 공용 전체도 함께)
	$(call 표시하며,시작,인프라,시작: $(스택))
_시작:
	@test -f .이니셜 || (read -p "이니셜(영문 2~3자, 예: gm): " i && echo $$i > .이니셜)
	@git config user.name >/dev/null || git config user.name "$$(cat .이니셜)"
	@git config user.email >/dev/null || git config user.email "$$(cat .이니셜)@mlops.local"
	$(COMPOSE_관측) up -d
	@if [ -n "$(filter 레지스트리,$(스택))" ]; then $(COMPOSE_공용) up -d registry; fi
	@if [ -n "$(filter-out 관측 레지스트리,$(스택))" ]; then $(COMPOSE_공용) up -d && { [ ! -f 도구/클러스터연결.sh ] || bash 도구/클러스터연결.sh --조용히; }; fi
	@if [ -n "$(filter 파이프라인 전부,$(스택))" ]; then $(COMPOSE_파이프라인) up -d && $(PY) 도구/파이프라인.py --서버기다림; fi
	@if [ -n "$(filter 감시 전부,$(스택))" ]; then $(COMPOSE_감시) up -d; fi
	@if [ -n "$(filter llm 전부,$(스택))" ]; then $(COMPOSE_LLM) up -d && sleep 3 && $(PY) llm/안전장치.py --모드 상태 >/dev/null 2>&1; curl -sf -X POST localhost:8001/index -H 'Content-Type: application/json' -d '{}' >/dev/null && echo "매뉴얼 색인 완료" || echo "(llm-api 준비 중 — 잠시 뒤 make 시작 스택=llm 다시)"; fi
	@if [ -n "$(filter gitea 전부,$(스택))" ]; then docker network inspect kind >/dev/null 2>&1 && $(COMPOSE_GITEA) up -d || echo "gitea는 kind 클러스터가 먼저 있어야 합니다: kind create cluster --config k8s/kind-config.yaml"; fi
	@echo "인프라 대시보드: $(대시보드주소)   (make 대시보드 로 열기)"
	@$(PY) 검증/점검.py --단계 시작 || true

검사: ## 내 환경 점검 (모두 초록불이면 다음으로 갑니다)
	@$(PY) 검증/점검.py

정리: ## 오늘 띄운 것 내리기 (데이터 보존, 대시보드는 켜 둔다)  [관측=끔 이면 대시보드도 끈다]
	$(call 표시하며,정리,인프라)
_정리:
	-$(COMPOSE_LLM) down 2>/dev/null
	$(if $(wildcard compose/파이프라인.yml),-$(COMPOSE_파이프라인) down 2>/dev/null)
	-$(COMPOSE_감시) down 2>/dev/null
	-$(COMPOSE_GITEA) down 2>/dev/null
	$(COMPOSE_공용) down
	@if [ "$(관측)" = "끔" ]; then $(COMPOSE_관측) down; fi
	@echo "정리 완료. 데이터베이스와 저장소의 기록은 남아 있습니다(볼륨 보존)."

대시보드: ## 인프라 대시보드 열기 (http://localhost:3000)
	@curl -sf localhost:3000/api/health >/dev/null || (echo "대시보드가 꺼져 있습니다. 먼저 make 시작" && exit 1)
	@echo "인프라 대시보드: $(대시보드주소)"
	@if command -v explorer.exe >/dev/null; then explorer.exe "$(대시보드주소)" || true; \
	 elif command -v open >/dev/null; then open "$(대시보드주소)"; \
	 elif command -v xdg-open >/dev/null; then xdg-open "$(대시보드주소)" >/dev/null 2>&1 || true; fi

표시: ## 대시보드에 표시 남기기  make 표시 내용="컨테이너 열 개 띄움"  [시각=14:20 이면 오늘 그 시각에]
	@$(PY) 도구/표시.py --내용 "$(내용)" $(if $(시각),--시각 $(시각),)

부하: ## CPU·메모리·디스크·네트워크·GPU에 30초 동안 부하 걸기  make 부하 종류=CPU|메모리|디스크|네트워크|GPU  [코어=4 크기=4 초=30 주소=… 모델=…]
	$(call 표시하며,부하,인프라,부하: $(종류))
_부하:
	@test -n "$(종류)" || (echo "종류가 필요합니다: make 부하 종류=CPU" && exit 2)
	@$(PY) 도구/부하.py --종류 $(종류) $(if $(코어),--코어 $(코어),) $(if $(크기),--크기 $(크기),) $(if $(초),--초 $(초),) $(if $(주소),--주소 $(주소),) $(if $(모델),--모델 $(모델),)

# 'make 웹서버 닫기'는 목표 두 개(웹서버, 닫기)로 읽힌다. 닫기가 함께 오면 웹서버가 닫는 쪽으로 돈다(감싼 안쪽 make에도 전한다)
export WEBSERVER_ACTION ?= $(if $(filter 닫기,$(MAKECMDGOALS)),닫기,열기)
웹서버: ## 이름이 다른 작은 웹 서버 세 개를 아무 포트에나 띄우기(포트는 알려 주지 않음). 모두 닫기는 make 웹서버 닫기  (첫째 날 실습 4)
	$(call 표시하며,웹서버,인프라,$(if $(filter 닫기,$(WEBSERVER_ACTION)),웹 서버 닫기,웹 서버 세 개))
_웹서버:
	@$(PY) 도구/웹서버.py $(if $(filter 닫기,$(WEBSERVER_ACTION)),--닫기,)
닫기:
	@:

가상머신크기: ## 가상 머신(WSL2) 크기 보기. 바꾸기는 make 가상머신크기 메모리=8GB 코어=4 스왑=0 (가상 머신을 끈다)
	@$(PY) 도구/가상머신크기.py $(if $(메모리),--메모리 $(메모리),) $(if $(코어),--코어 $(코어),) $(if $(스왑),--스왑 $(스왑),)

복구: ## 가상 머신 크기를 첫째 날 값(메모리 24GB, 코어 12개, 스왑 8GB)으로 되돌리기 (가상 머신을 끈다)
	@$(PY) 도구/가상머신크기.py --복구

실습준비: ## 오늘 실습에 쓸 것을 미리 만들기 (둘째 날 실습 2)
	$(call 표시하며,실습준비,인프라)
_실습준비:
	@docker rm -f a-running b-stopped c-ghost >/dev/null 2>&1 || true
	@docker run -d --name a-running --restart unless-stopped httpd >/dev/null
	@docker run -d --name b-stopped httpd >/dev/null && docker stop b-stopped >/dev/null
	@docker run --name c-ghost alpine sh -c 'exit 1' >/dev/null 2>&1 || true
	@echo "실습 준비를 마쳤습니다."

클러스터: ## kind 클러스터 만들기(노드 셋, 이미지 저장소 연결, 방 qa·prod, 파드 측정기). 이미 있으면 빠진 연결만 채움 (셋째 날)
	$(call 표시하며,클러스터,인프라,클러스터 만들기)
_클러스터:
	@bash 도구/클러스터.sh

고장설계도: ## 셋째 날 실습 2의 설계도 세 장 만들기(k8s/qa/demand-1~3.yaml, 사람마다 다름)  [다시=1 이면 처음 상태로]
	$(call 표시하며,고장설계도,인프라,고장 설계도 만들기)
_고장설계도:
	@$(PY) 도구/고장설계도.py $(if $(다시),--다시,)

데이터작업: ## 데이터 작업을 메모리 한도를 걸고 실행(스왑 없음, 쿠버네티스와 같은 조건)  make 데이터작업 한도=512m  (둘째 날 실습 6)
	$(call 표시하며,데이터작업,인프라,데이터 작업: $(한도))
_데이터작업:
	@test -n "$(한도)" || (echo "한도가 필요합니다. 예: make 데이터작업 한도=512m" && exit 2)
	@docker rm -f job-$(한도) >/dev/null 2>&1 || true
	@echo "메모리 한도 $(한도), 스왑 없이 데이터 작업을 띄웁니다(컨테이너 이름 job-$(한도))."
	@echo "  docker run --name job-$(한도) --memory $(한도) --memory-swap $(한도) -v .:/작업 $(REGISTRY)/mlops-base:2026.10 python 도구/데이터작업.py"
	@docker run --name job-$(한도) --memory $(한도) --memory-swap $(한도) -v .:/작업 $(REGISTRY)/mlops-base:2026.10 python 도구/데이터작업.py; \
	set -- $$(docker inspect job-$(한도) --format '{{.State.OOMKilled}} {{.State.ExitCode}}'); \
	echo "기록(docker inspect): 메모리 부족 $$1, 종료 코드 $$2"; \
	if [ "$$2" = "0" ]; then echo "결과: 끝까지 갔습니다."; \
	elif [ "$$1" = "true" ]; then echo "결과: 메모리 한도를 넘어 강제 종료됐습니다."; \
	elif [ "$$2" = "137" ]; then echo "결과: 강제 종료됐습니다(종료 코드 137). 한도 근처에서는 기록에 메모리 부족 표시가 빠지기도 합니다."; \
	else echo "결과: 종료 코드 $$2로 끝났습니다."; fi

형식재기: ## 파일 형식의 비용 재기(크기, 읽기 시간, 최고 메모리)  make 형식재기 데이터=따릉이_전체|따릉이|수요  (넷째 날 실습 2)
	$(call 표시하며,형식재기,데이터 보관,형식재기: $(데이터))
_형식재기:
	@case "$(데이터)" in 따릉이_전체) n=fmt-trip-all;; 따릉이) n=fmt-trip;; 수요) n=fmt-demand;; \
	  *) echo "데이터가 필요합니다. 예: make 형식재기 데이터=따릉이  (따릉이_전체, 따릉이, 수요 가운데 하나)"; exit 2;; esac; \
	$(PY) 도구/형식재기.py --비교파일 $(데이터) || exit 1; \
	docker rm -f $$n >/dev/null 2>&1 || true; \
	echo "  docker run --name $$n -u $$(id -u):$$(id -g) -v .:/작업 $(REGISTRY)/mlops-base:2026.10 python 도구/형식재기.py --재기 $(데이터)"; \
	docker run --name $$n -u $$(id -u):$$(id -g) -v .:/작업 $(REGISTRY)/mlops-base:2026.10 python 도구/형식재기.py --재기 $(데이터)

파이프라인: ## 흐름 하나를 컨테이너에서 한 번 실행(기록은 Prefect 서버에)  make 파이프라인 이름=따릉이_월별 달=2018-07 [고장=잠깐|1|2|3]  (다섯째 날)
	$(call 표시하며,파이프라인,파이프라인,파이프라인: $(이름) $(달)$(if $(고장), 고장 $(고장)))
_파이프라인:
	@$(PY) 도구/파이프라인.py --이름 "$(이름)" --달 "$(달)" $(if $(고장),--고장 $(고장),)

실험: ## 설정 파일 params.yaml대로 모델을 만들고 실험 기록 서버(MLflow)에 기록  [이름표=첫실험, 설정 하나 바꾸기: 최대깊이=3 | 학습률=0.3 | 모델=rf, 목록의 차례 1번 실행의 값으로 다시: 다시=1]
	$(call 표시하며,실험,학습,실험$(if $(이름표), $(이름표)))
_실험:
	@$(PY) 도구/실험.py 학습 $(if $(or $(이름표),$(별명)),--이름표 "$(or $(이름표),$(별명))",) $(if $(or $(모델),$(종류)),--모델 "$(or $(모델),$(종류))",) $(if $(학습률),--학습률 "$(학습률)",) $(if $(최대깊이),--최대깊이 "$(최대깊이)",) $(if $(다시),--다시 "$(다시)",)

빌드: ## 예측 API 이미지를 만들어 로컬 레지스트리(localhost:5005)에 올리고, 설계도 k8s/qa/bike-api.yaml 의 image 줄 채우기  [태그=v1]
	$(call 표시하며,빌드,서빙,빌드: $(태그))
_빌드:
	docker build -t $(REGISTRY)/bike-api:$(태그)-$(이니셜) -f api/Dockerfile .
	docker push $(REGISTRY)/bike-api:$(태그)-$(이니셜)
	@echo "이미지: $(REGISTRY)/bike-api:$(태그)-$(이니셜)" && $(PY) 도구/설계도채우기.py "$(REGISTRY)/bike-api:$(태그)-$(이니셜)" && bash 도구/클러스터연결.sh --조용히

승인: ## 후보 모델을 내보내도 된다고 내 이름으로 승인하기(기록만 남는다. 내보내기는 make 배포)  make 승인 이름=홍길동
	$(call 표시하며,승인,감시·개선,승인: $(이름))
_승인:
	@# 이름이 비었는지, 기준을 통과한 판정이 있는지는 도구/승인.py 가 보고 한 줄로 알린다(2026-11-14. 줄 수를 지키려고 이 자리에 둔다)
	@# 6일판에는 Gitea 스택이 없어 검사 결과(도구/ci_상태.py)를 묻지 않는다. make 견주기 가 남긴 판정을 승인 도구가 확인한다
	@$(PY) 도구/승인.py --이름 "$(이름)"

요청: ## 예측 API에 요청 한 번 보내기  [포트=30696, 틀린 요청 보내기: 바꾸기=기온_C:99 | 빼기=기온_C | 경로=/predikt]
	$(call 표시하며,요청,서빙)
_요청:
	@$(PY) 도구/요청.py --포트 "$(포트)" --횟수 1 $(if $(바꾸기),--바꾸기 "$(바꾸기)",) $(if $(빼기),--빼기 "$(빼기)",) $(if $(경로),--경로 "$(경로)",)

요청30: ## 요청을 여러 번 이어서 보내기(코드, 예측, 버전, 파드를 한 줄씩)  [포트=30696 횟수=30 간격=0.5]
	$(call 표시하며,요청30,서빙,요청 $(횟수)번)
_요청30:
	@$(PY) 도구/요청.py --포트 "$(포트)" --횟수 $(횟수) $(if $(간격),--간격 "$(간격)",) $(if $(바꾸기),--바꾸기 "$(바꾸기)",) $(if $(빼기),--빼기 "$(빼기)",) $(if $(경로),--경로 "$(경로)",)

요청부하: ## 요청 여러 개를 정해진 시간 동안 동시에 보내기(지연 시간·버전 비율)  [포트=30696 종류=소요시간|수요 동시=4 시간=30]
	$(call 표시하며,요청부하,서빙,요청 $(or $(동시),4)개 동시 $(or $(시간),30)초 동안)
_요청부하:
	@$(PY) 도구/요청부하.py --포트 $(포트) $(if $(종류),--종류 $(종류),) $(if $(동시),--동시 $(동시),) $(if $(시간),--시간 $(시간),)

동시요청: ## 동시에 두 명이 LLM에게 질문 (GPU 1장 체험)
	$(call 표시하며,동시요청,서빙)
_동시요청:
	@$(PY) llm/동시요청.py $(if $(filter command line,$(origin 횟수)),--횟수 $(횟수),) $(if $(모델),--모델 $(모델),)

채점: ## 실제 값이 나온 뒤 한 달 치 예측의 평균 오차 세기  [달=2018-07]
	$(call 표시하며,채점,감시·개선,채점: $(or $(달),2018-07))
_채점:
	@COMPOSE_PROGRESS=quiet $(COMPOSE_감시) run --rm replay python 감시/재생.py --채점 $(if $(달),--현재 $(달),) $(if $(데이터),--데이터 $(데이터),)

재생: ## 한 달 치 요청을 하루씩 다시 흘려보내 드리프트 점수 보기  [현재=2018-07 기준=0.55 날짜=2018-07-01]
	$(call 표시하며,재생,감시·개선,재생: $(or $(현재),2018-07)$(if $(기준), 기준 $(기준))$(if $(날짜), $(날짜)))
_재생:
	@COMPOSE_PROGRESS=quiet $(COMPOSE_감시) run --rm replay python 감시/재생.py $(if $(데이터),--데이터 $(데이터),) $(if $(참조),--참조 $(참조),) $(if $(현재),--현재 $(현재),) $(if $(기준),--기준 $(기준),) $(if $(날짜),--날짜 $(날짜),)

안전장치: ## LLM 안전장치(질문 입력 검사) 켜고 끄기  [모드=켬|끔]
	$(call 표시하며,안전장치,서빙,안전장치: $(or $(모드),켬))
_안전장치:
	@$(PY) llm/안전장치.py --모드 $(or $(모드),켬)

# ==== 2026-11-14부터 이 파일에 더하는 줄은 여기 아래에만 둔다 ====
# 위쪽에 줄을 끼우면 줄 번호가 밀린다. make가 실패할 때 찍는 "make: *** [Makefile:151: 파이프라인] Error 2" 같은 줄이 덱의 화면과 달라진다
# (다섯째 날 캡처 스물네 곳에 151과 153이 찍혀 있다). 위쪽은 줄 수가 그대로이게 한 줄을 한 줄로만 고친다.
#
# 위쪽에서 고친 두 줄(2026-11-14):
#   도움말: 목록을 고르는 grep에 한글 범위([가-힣])를 쓰지 않는다. 학생 PC Ubuntu의 로캘(C.UTF-8)에서는 그 범위가 "Invalid collation character"로
#           멈춰 목록이 비었다(검증 PC). 글자를 바이트로 읽게 하고(LC_ALL=C), 영문·밑줄·점으로 시작하지 않는 타겟 가운데 설명(##)이 붙은 줄을 고른다.
#   _정리:  파이프라인 줄은 그 compose 파일이 있을 때만 돈다. 다섯째 날 묶음을 받기 전에는 파일이 없으므로, 그 전의 make 정리 화면이 첫째 날 킷과 같게 한다.
#
# ---- 값이나 이름을 틀리게 쳤을 때(2026-11-14. 첫째 날 수업이 종류=cpu 에서 멈췄다) ----
# 명령 줄에서 준 값만 본다. 제대로 친 값은 한 글자도 바뀌지 않는다. 안쪽 make(_타겟)도 이 줄들을 지나가므로 같은 값이 된다.
#   종류=cpu, 종류=Gpu → CPU, GPU (memory, disk, network는 메모리, 디스크, 네트워크로)   스택=LLM → llm   한도=512M → 512m   태그=V2 → v2
소문자로 = $(subst A,a,$(subst B,b,$(subst C,c,$(subst D,d,$(subst E,e,$(subst F,f,$(subst G,g,$(subst H,h,$(subst I,i,$(subst J,j,$(subst K,k,$(subst L,l,$(subst M,m,$(subst N,n,$(subst O,o,$(subst P,p,$(subst Q,q,$(subst R,r,$(subst S,s,$(subst T,t,$(subst U,u,$(subst V,v,$(subst W,w,$(subst X,x,$(subst Y,y,$(subst Z,z,$(1)))))))))))))))))))))))))))
대문자로 = $(subst a,A,$(subst b,B,$(subst c,C,$(subst d,D,$(subst e,E,$(subst f,F,$(subst g,G,$(subst h,H,$(subst i,I,$(subst j,J,$(subst k,K,$(subst l,L,$(subst m,M,$(subst n,N,$(subst o,O,$(subst p,P,$(subst q,Q,$(subst r,R,$(subst s,S,$(subst t,T,$(subst u,U,$(subst v,V,$(subst w,W,$(subst x,X,$(subst y,Y,$(subst z,Z,$(1)))))))))))))))))))))))))))
ifeq ($(origin 종류),command line)
override 종류 := $(patsubst MEMORY,메모리,$(patsubst DISK,디스크,$(patsubst NETWORK,네트워크,$(call 대문자로,$(종류)))))
endif
ifeq ($(origin 스택),command line)
override 스택 := $(call 소문자로,$(스택))
endif
ifeq ($(origin 한도),command line)
override 한도 := $(call 소문자로,$(한도))
endif
ifeq ($(origin 태그),command line)
override 태그 := $(call 소문자로,$(태그))
endif
# 이름을 틀리게 쳤을 때(코어=16 을 코아=16 으로): 이 파일이 쓰지 않는 한글 이름을 한 줄로 알려 준다. 명령은 멈추지 않고 그 값 없이 돈다.
# 새 명령에 새 이름을 쓰면 아래 목록에 더한다. 더하지 않으면 제대로 친 명령에도 주의 줄이 찍힌다(tests/test_킷명령.py가 잡는다).
아는이름 := 스택 관측 내용 시각 종류 코어 크기 초 주소 모델 메모리 스왑 다시 한도 데이터 이름 달 고장 이름표 별명 태그 이니셜 파일 포트 횟수 동시 시간 참조 현재 모드 날짜 최대깊이 학습률 실행 버전 별칭 바꾸기 빼기 경로 간격 기준 개수 전체
ifeq ($(MAKELEVEL),0)
영문머리 := $(foreach 글자,A B C D E F G H I J K L M N O P Q R S T U V W X Y Z a b c d e f g h i j k l m n o p q r s t u v w x y z _,$(글자)%)
모르는이름 := $(strip $(filter-out $(아는이름) $(영문머리),$(foreach 변수,$(.VARIABLES),$(if $(findstring command line,$(origin $(변수))),$(변수)))))
ifneq ($(모르는이름),)
$(info 주의: 실습 킷에 없는 이름이라 쓰이지 않습니다: $(모르는이름)   (쓸 수 있는 이름은 make 도움말 의 대괄호 안에 있습니다))
endif
endif

# ---- 다섯째 날 오후(2026-11-14): 실험 기록, 모델 레지스트리 ----
# 실험 기록 서버(MLflow)를 쓰는 일은 바탕 이미지의 컨테이너에서 돈다(도구/실험.py). MLflow와 scikit-learn이 그 이미지에 들어 있기 때문이다.
# 위쪽에서 한 줄씩 고친 것: 실험(컨테이너에서, 값 하나를 명령에서 바꾸기), 빌드(설계도의 image 줄 채우기), 손님·손님30을 요청·요청30으로, 포트의 기본값 30696.
.PHONY: 실험목록 등록 별칭 모델목록 예측
실험목록: ## 실험 기록 서버에 쌓인 실행을 표로 보기(실행 번호, 설정값, 학습 파일의 번호, 오차)
	@$(PY) 도구/실험.py 목록

등록: ## 실행 하나의 모델을 레지스트리에 올리기(새 버전 번호가 붙는다). 그냥 치면 오차가 가장 작은 실행  [실행=2 처럼 목록의 차례, 또는 실행 번호 앞 여덟 자]
	$(call 표시하며,등록,학습,모델 올리기)
_등록:
	@$(PY) 도구/실험.py 등록 $(if $(실행),--실행 "$(실행)",)

별칭: ## 별칭 champion을 붙이거나 옮기기. 그냥 치면 올린 버전 가운데 오차가 가장 작은 버전에  [버전=2]
	$(call 표시하며,별칭,서빙,별칭 옮기기)
_별칭:
	@$(PY) 도구/실험.py 별칭 $(if $(버전),--버전 "$(버전)",) $(if $(별칭),--별칭 "$(별칭)",)

모델목록: ## 레지스트리에 올린 버전과 별칭을 표로 보기
	@$(PY) 도구/실험.py 모델목록

예측: ## 별칭 champion으로 모델을 읽어 한 건 예측하기(어느 버전이 답했는지 함께 찍는다)
	$(call 표시하며,예측,서빙)
_예측:
	@$(PY) 도구/실험.py 예측

# ---- 여섯째 날(주제 23~25): 다시 학습, 견주기, 배포, 조금씩 내보내기, 계보 (2026-11-14) ----
# 재학습과 견주기는 바탕 이미지의 컨테이너에서 돈다(도구/바탕에서.py). 배포, 조금씩, 계보는 이 PC에서 kubectl과 실험 기록 서버에 묻는다.
.PHONY: 재학습 견주기 배포 조금씩 계보
재학습: ## 그 달의 데이터로 다시 학습해 모델 레지스트리에 후보(별칭 challenger)로 올리기  make 재학습 달=2018-07
	$(call 표시하며,재학습,감시·개선,재학습: $(달))
_재학습:
	@$(PY) 도구/재학습.py --달 "$(달)" $(if $(다시),--다시,)

견주기: ## 지금 쓰는 모델과 후보를 같은 달의 데이터로 견주기. 기준을 주면 통과인지 미달인지 판정  [기준=0.5]
	$(call 표시하며,견주기,감시·개선,견주기$(if $(기준), 기준 $(기준)))
_견주기:
	@$(PY) 도구/견주기.py $(if $(기준),--기준 "$(기준)",) $(if $(달),--달 "$(달)",)

배포: ## 승인한 모델 버전으로 예측 API의 파드를 차례로 바꾸기(승인 기록이 없으면 멈춘다)
	$(call 표시하며,배포,서빙,배포)
_배포:
	@$(PY) 도구/배포.py

조금씩: ## 파드 열 개 가운데 몇 개만 새 모델 버전으로 띄우기  make 조금씩 개수=1  [개수=10 이면 모두 새 버전, 0 이면 모두 옛 버전]
	$(call 표시하며,조금씩,서빙,조금씩: $(개수)개)
_조금씩:
	@$(PY) 도구/조금씩.py --개수 "$(개수)" --전체 "$(전체)"

계보: ## 지금 나가는 예측 하나에서 모델 버전, 실행 번호, 데이터 번호, 이미지 태그, 승인 기록 찾기  [포트=30696]
	$(call 표시하며,계보,감시·개선,계보)
_계보:
	@$(PY) 도구/계보.py --포트 "$(포트)"

# ---- 스페셜 B(2026-11-14): 경보 기준 세 값마다 경보가 울린 날 수를 한 번에 보기 ----
# 감시/재생.py와 같은 식으로 드리프트 점수를 한 번 계산하고 세 값으로 센다(감시/경보기준.py). 감시 데이터베이스에는 쓰지 않는다.
.PHONY: 경보기준
경보기준:
	$(call 표시하며,경보기준,감시·개선,경보 기준 견주기: $(현재))
_경보기준:
	@COMPOSE_PROGRESS=quiet $(COMPOSE_감시) run --rm replay python 감시/경보기준.py $(if $(현재),--현재 $(현재),) $(if $(기준),--기준 "$(기준)",) $(if $(참조),--참조 $(참조),)
