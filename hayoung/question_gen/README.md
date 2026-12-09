# 문제생성 LLM (논제 추천)

**핵심 성과**
- 파인튜닝 후 찬반 질문 형식 준수 **0/30 → 30/30**, 코드 검사 탈락 **42/54 → 1/60** (같은 30세트, [전/후 비교](runs/ax_qg_v1/eval_before_after.md))
- 학습에 안 쓴 키워드 20 + 기사 10, **30세트 모두 논제 2개**, 학습 데이터 베낌 **0**
- 판단·생성·검수를 원본 NF4 한 벌 + 어댑터 켜고 끄기로 처리해 **GPU 최대 4.92GiB**(8GB 카드에 들어가는 크기)
- 서비스 요청 1건당 **1.3~2.3초**(RTX 4090)
- 검증 손실로 과적합 전 **step 60 선택**(검증 손실 1.505)

서당 메뉴에서 학생이 **분야(카테고리)를 고르고 자연어로 요청**하면, 논술 **논제 2개**를 추천한다.
"최신 이슈로 추천해 줘" 같은 요청이면 정책브리핑 뉴스를 찾아 기사로 논제를 만들고 출처(제목·부처·날짜·링크)를 붙인다.
같은 학생의 앞선 요청을 기억해 이어서 추천한다(멀티턴).

- 모델: SKT **A.X 4.0 Light**(7B) 4비트(NF4) + 논제 생성용 **LoRA 어댑터**(1,100행으로 학습, step 60)
- 작업 마무리: 2026-12-09 (코드 동결). 개발 과정·시행착오는 [`개발과정.md`](개발과정.md).

## 내 역할

| 누가 | 한 일 |
|---|---|
| 나 | 문제 정의, 기준선 설계·채점 기준, 뉴스 API 조사·선정, 학습 데이터 1,100행 제작·검토, 필터 기준 결정, 코드 구성, QLoRA 학습·NF4 양자화·평가 실행(서버 166, RTX 4090), 결과 판단과 방향 전환 결정 |
| AI 도구(Claude Code) | 코드 작성·실행 보조, 일부 품질 판정(개발과정 5장의 모델 비교 판정) |

## 흐름 (`ft/qg_service.py`의 `QGService.recommend`)

```
학생 요청 + 현재 카테고리 (+ student_id)
  → ① 판단(judge): 어댑터 끄고 원본 A.X로 keyword·category·news·difficulty 판단 (prompts/judge.txt)
       코드 규칙: 카테고리 전환, 고정 안내 멘트, 지어낸 키워드 제거, 직전 키워드 이어받기
  → ② (뉴스 필요 시) 뉴스 MCP search_news: 최근 3일 → 7일 → 14일 안에서 카테고리에 맞는 기사 먼저
  → ③ 생성: 어댑터 켜고 "카테고리/키워드/(기사 제목·요약)" → "1. … 2. …"
  → ④ 검수: topic_filters(형식·사실 오류) + 두 논제 중복 + 이미 보여 준 논제와 중복 + 원본 A.X(뻔함·비문·사실 오류)
  → 출처는 코드가 붙임. 관련 기사로 2개를 못 채우면 "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요." + 일반 논제 2개
```

```mermaid
flowchart TD
    A["학생 요청 + 현재 카테고리"] --> B["① 판단: 어댑터 끔<br/>keyword·category·news·difficulty"]
    B -->|뉴스 필요| C["② 뉴스 MCP search_news<br/>최근 3일 → 7일 → 14일"]
    B -->|뉴스 불필요| D["③ 생성: 어댑터 켬<br/>논제 2개"]
    C -->|관련 기사 있음| D
    C -->|관련 기사 부족| G["일반 논제로 대체<br/>+ 안내 멘트"]
    G --> D
    D --> E["④ 검수: 코드 검사 + 중복 + 원본 A.X"]
    E --> F["출처(제목·부처·날짜·링크)를 코드가 붙여 응답"]
```

## 예시 입출력

`runs/ax_qg_v1/service_demo_adapter_latest.jsonl` 첫 줄(실시간 뉴스, 2026-12-09 실행).

- **요청**: 카테고리 `사회`, "최신 이슈에 기반한 논제를 추천해줘"
- **논제**
  1. 의사가 부족한 지역에 의사를 의무적으로 배치하는 것은 정당한가?
  2. 의사가 부족한 지역에 의사를 보내기 위해 의대 정원을 늘려야 하는가?
- **출처**: 「지역의사지원센터 내년 1월 출범…선발부터 정착까지 전 과정 지원」 · 대한민국 정책브리핑 · 보건복지부 · 2026-12-08

## 학습 손실

![QLoRA 학습·검증 손실](runs/ax_qg_v1/loss_curve.png)

step 60 뒤로 학습 손실은 계속 내려가지만 검증 손실은 다시 올라서(과적합) checkpoint-60을 최종 어댑터로 골랐다. 그림 만들기: `python ft/plot_loss.py`.

- 모델은 **원본 A.X NF4를 한 번만 올리고 어댑터를 켜고 끈다**(판단·검수 = 끔, 생성 = 켬). GPU 최대 4.92GiB(4090에서 측정).
- 학생별 대화 상태(category·keyword·interests·shown)는 지금 **서버 메모리**에 있다(재시작하면 사라짐).

## 파일

| 파일 | 하는 일 |
|---|---|
| `ft/qg_service.py` | 서비스 본체 `QGService` (판단 → 뉴스 → 생성 → 검수, 멀티턴 상태) |
| `ft/qg_format.py` | 학습·서비스 공용 입력 템플릿 |
| `ft/train_qlora.py` | QLoRA 학습(학습/검증 9:1, 검증 손실 최저 체크포인트 선택) |
| `ft/merge_quant.py` | 어댑터 병합 후 NF4 저장(merged_nf4, 생성만 따로 돌릴 때) |
| `ft/eval_gen.py`, `ft/compare_eval.py` | 학습에 안 쓴 키워드 20 + 기사 10세트 생성 시험, 비교표 |
| `ft/compare_before_after.py` | 파인튜닝 전(원본 NF4)/후(어댑터) 비교표 → `runs/ax_qg_v1/eval_before_after.md` |
| `ft/plot_loss.py` | 학습·검증 손실 그래프 → `runs/ax_qg_v1/loss_curve.png` |
| `ft/run_service_demo.py` | 서비스 실행 예(카테고리+키워드 3, 최신 이슈 3, `--latest` 실시간 뉴스) |
| `ft/run_multiturn_demo.py` | 한 학생 4턴 멀티턴 시험 |
| `judge.py` | 1단계 판단 프롬프트·파서·코드 규칙(서비스가 import) + 판단 평가 |
| `topic_filters.py` | 논제 형식·사실 오류·중복 검사(v3, 느슨한 기준) |
| `policy_news.py` | 정책브리핑 정책뉴스 API 클라이언트(날짜 범위 수집 → 로컬에서 키워드·카테고리 고르기, 실패 시 캐시) |
| `news_mcp_server.py`, `news_client.py` | 뉴스 MCP 서버(stdio)·클라이언트. 훈장님 에이전트도 같이 쓰도록 MCP로 만듦 |
| `prompts/judge.txt` | 판단 프롬프트 |
| `prompts/system.txt`, `prompts/gen_system.txt`, `prompts/difficulty.txt`, `prompts/topic_rules.txt` | 기준선 서비스 프롬프트, 학습 데이터 생성용 지시, 난이도 지시, 논제 기준(느슨본) |
| `data/학습용_논제_통합_1100.csv` | 학습 데이터(일반 1,000 + 기사 100, 열: 카테고리·키워드·기사 제목·기사 요약·논제1·논제2). 서버 166에서는 `question_gen/` 바로 아래에 있음 |
| `devset.jsonl`, `judge_extra.jsonl`, `build_devset.py`, `chips_draft.json` | 판단 평가셋(개발용 50턴 + 애매한 경우), 만들기 코드, 칩 초안 — **학습에 넣지 않음** |
| `run_baseline.py`, `fake_news.py`, `score.py` | 1차 기준선(프롬프팅만) 실행·자동 채점 |
| `gen_data.py`, `gen_kw.py` | A.X 자체 생성으로 학습 데이터 만들기(이후 중단, 개발과정 참고) |
| `구현방식_v2.md` | 구현 방식 설계(2026-12-08) |
| `runs/ax_qg_v1/` | 학습·시험 결과 요약: `결과_보고.md`, 손실 기록, 시험 요약, 판단 비교 로그, 서비스·멀티턴 실행 결과 |

## 서버 166에 있는 것 (저장소에 없음)

서버 `~/josun/question_gen` 기준.

| 것 | 위치 | 크기 |
|---|---|---|
| **최종 어댑터** (= checkpoint-60) | `runs/ax_qg_v1/adapter/` | 163MB |
| 체크포인트 | `runs/ax_qg_v1/ckpt/` (checkpoint-60이 최종) | — |
| 병합 4비트 모델(4060 생성 전용) | `runs/ax_qg_v1/merged_nf4/` | 4.6GB |
| 병합 bf16(비교용) | `runs/ax_qg_v1/merged_bf16/` | 14GB |
| 원본 모델 | 허깅페이스 캐시 `skt/A.X-4.0-Light` | — |
| 뉴스 캐시 | `news_cache.json` (API 실패 시 대체) | — |
| 뉴스 API 키 | `.env`의 `POLICY_NEWS_KEY` (chmod 600) | — |

- 환경: `~/miniconda3/envs/llm-torch` (torch 2.6.0+cu124, transformers 5.20.2, peft 0.21.2, bitsandbytes, mcp 2.3.0)

## 실행 (서버 166)

> 저장소에는 `news_cache.json`과 뉴스 키(`.env`)가 없어서, 키 없이 받으면 뉴스 기능은 동작하지 않는다(서버 166에서 실행하거나 `.env`에 `POLICY_NEWS_KEY`를 넣어야 함).

```bash
cd ~/josun/question_gen
P=~/miniconda3/envs/llm-torch/bin/python

# 서비스 실행 예 (실시간 뉴스: .env 키 필요, 실패하면 news_cache.json)
$P ft/run_service_demo.py --latest          # → runs/ax_qg_v1/service_demo_adapter_latest.jsonl
$P ft/run_multiturn_demo.py                 # → runs/ax_qg_v1/multiturn_demo.jsonl

# 학습·병합·시험 (다시 할 때)
$P ft/train_qlora.py --csv 학습용_논제_통합_1100.csv --out runs/ax_qg_v1   # 저장소에서는 --csv data/학습용_논제_통합_1100.csv
$P ft/merge_quant.py --run runs/ax_qg_v1
$P ft/eval_gen.py --model skt/A.X-4.0-Light --adapter runs/ax_qg_v1/adapter --load-4bit --tag adapter_nf4   # 학습 키워드를 피하려고 CSV를 읽음(기본 경로는 서버 위치, 저장소에서는 --csv data/...)
$P ft/compare_eval.py runs/ax_qg_v1 bf16 nf4 adapter_nf4

# 파인튜닝 전/후 비교 (기사 10세트를 12-08 시험과 같게 하려고 그때 뉴스 캐시 스냅숏을 씀)
C=news_cache_bak_20261209.json
$P ft/eval_gen.py --model skt/A.X-4.0-Light --load-4bit --news-cache $C --tag base_nf4
$P ft/eval_gen.py --model skt/A.X-4.0-Light --load-4bit --news-cache $C --max-new-tokens 1024 --tag base_nf4_long
$P ft/eval_gen.py --model skt/A.X-4.0-Light --adapter runs/ax_qg_v1/adapter --load-4bit --news-cache $C --tag adapter_nf4_rerun
$P ft/compare_before_after.py runs/ax_qg_v1
$P ft/plot_loss.py

# 판단 평가 (devset + judge_extra)
$P judge.py --load-4bit
```

코드에서 쓰기:
```python
from news_client import NewsMCP
from qg_service import QGService            # ft/ 를 sys.path에
async with NewsMCP() as news:                # 백엔드 시작 시 한 번
    svc = QGService("runs/ax_qg_v1", news)
    resp, meta = await svc.recommend("사회", "최신 이슈로 추천해줘", student_id="s1")   # resp: 학생에게 줄 JSON, meta: 판단·검수 기록
```
(`NewsMCP` 사용법은 `news_client.py` 머리말 참고)

## 남은 일
- 난이도 재학습: 판단은 난이도를 알지만 학습 데이터에 난이도 칸이 없어 생성에 반영 안 됨
- 대화 상태를 DB에 저장(지금은 서버 메모리)
- 앱 화면 연결, 4060(8GB) 실제 속도 측정
- 보류 중인 결정: 검수 강화, 키워드+기사 조합 학습, 중복 기준 0.5가 엄격할 수 있음
