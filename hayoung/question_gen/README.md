# 문제생성 LLM (논제 추천)

서당 메뉴에서 학생이 **분야(카테고리)를 고르고 자연어로 요청**하면 논술 **논제 2개**를 추천한다.
"최신 이슈로 추천해 줘" 같은 요청이면 정책브리핑 뉴스를 찾아 그 기사로 논제를 만들고 출처(제목·부처·날짜·링크)를 붙인다.
같은 학생의 앞선 요청을 기억해 이어서 추천하고, 앱의 "↻ 다시 추천"을 누르면 이미 보여 준 논제와 겹치지 않는 새 2개를 준다.

- 모델: SKT **A.X 4.0 Light**(7B) 4비트 + 논제 생성용 **LoRA 어댑터**(1,100행으로 학습, step 60)
- 문서: 개발 과정·시행착오는 [`개발과정.md`](개발과정.md), 지금 구현의 자세한 동작은 [`구현방식_v2.md`](구현방식_v2.md)(12-08 설계 원문은 커밋 `d2a5d3b`판), 학습·양자화 보고는 [`runs/ax_qg_v1/결과_보고.md`](runs/ax_qg_v1/결과_보고.md)

## 발표용 핵심 숫자

| 항목 | 숫자 | 무엇을 쟀나 | 근거 파일 |
|---|---|---|---|
| 파인튜닝 전 → 후 서비스 형식 | **0/30 → 30/30** | 학습에 없는 키워드 20 + 기사 10 = 같은 30세트. 답이 `1. …` `2. …` 두 줄뿐인지 | `runs/ax_qg_v1/eval_before_after.md` |
| 파인튜닝 전 → 후 코드 검사 탈락 | **42/54 → 1/60** | 같은 30세트에서 나온 논제 중 `topic_filters` 검사에 걸린 수(전은 형식을 안 지켜 제목만 뽑은 54개 기준) | `runs/ax_qg_v1/eval_before_after.md` |
| 요청 판단 정확도 | 카테고리 **81/81**, 뉴스 필요 여부 **80/80**(지금 서버 W4A16: 81/81, 78/80) | 판단 평가셋 81건(프롬프트를 고칠 때 보던 셋) | `runs/ax_qg_v1/judge_base_nf4.log`, `runs/ax_qg_v1/eval_vllm_w4a16_summary.json` |
| 기사 논제 읽어 본 품질 | 20개 중 **2~3개 어색** | 기사 10세트(논제 20개)를 읽어 판정, 병합 bf16·병합 NF4 각각 | `runs/ax_qg_v1/결과_보고.md` 3장 |
| 생성 속도(지금 서버) | 1세트 **0.57초** | vLLM W4A16 본체, RTX 4090, 논제 2개 생성 호출만 | `runs/ax_qg_v1/eval_vllm_w4a16_summary.json` |

> 개발과정에 나오는 **45%·50%·57%** 는 최종 모델의 불량률이 아니다. 파인튜닝 전, 학습 데이터를 모델이 스스로 만들 수 있는지 엄격한 기준으로 본 초기 시험(12-08)의 숫자다(아래 "결과" 참고).

## 지금 상태 (2026-12-15 기준)

| 날짜 | 무엇 | 누가 |
|---|---|---|
| 12-08 ~ 12-09 | 기준선 → 설계 → 학습 데이터 → QLoRA 학습 → 서비스 연결 → 실시간 뉴스 → 멀티턴 기억. 12-09에 문제생성 코드 동결 | 나 |
| 12-09 ~ 12-11 | API 서버(`/qg/recommend`, `/qg/reset`, `hayoung/server`), 앱 연결, 서당 화면(탭 4개, 뉴스 출처 표시) | 나 |
| 12-12 | vLLM 모드: vLLM 하나에 원본 A.X 한 번 + 어댑터 여럿(훈장님·문제생성·평가)을 올려 이름으로 골라 부름(`e46e8ed`) | 팀원 |
| 12-14 | 앱 점검(U9)에서 나온 꼬인 논제를 서비스 검수에서 거르고 다시 뽑음(`awkward_issue`, `0588856`), 문서의 "논제 5개"를 2개로 맞춤(`d2a5d3b`) | 팀원 |
| 12-15 | 서버 vLLM 본체를 4비트 **W4A16**으로 바꾸기 전에 vLLM 경로로 문제생성을 다시 시험(bf16 본체와 비교, `ft/eval_vllm.py`), 도커(compose)로 배포 | 팀원 |

- 학습·어댑터(step 60)는 12-09 이후 바뀌지 않았다. 어댑터는 NF4 본체로 학습했고, 서버에서는 다시 학습하지 않고 W4A16 본체에 얹는다.
- 서버 166의 문제생성·서버 코드는 이 저장소 main과 같다(12-15 확인: 작업 폴더 45개, 배포 컨테이너 59개 파일 비교).
- 12-14 점검 보고서: 깃 커밋 기준 문제생성 관련 점검 항목은 U9 하나(`0588856`). 보고서 원본은 찾지 못함.

## 내 역할

| 누가 | 한 일 |
|---|---|
| 나 | 문제 정의, 기준선 설계·채점 기준, 뉴스 API 조사·선정, 학습 데이터 1,100행 제작·검토, 필터 기준 결정, 코드 구성, QLoRA 학습·NF4 양자화·평가 실행(서버 166, RTX 4090), 결과 판단과 방향 전환 결정, API 서버·앱 연결 |
| AI 도구(Claude Code) | 코드 작성·실행 보조, 일부 품질 판정(개발과정 6장의 모델 비교 판정) |
| 팀원 | vLLM 모드(12-12), 꼬인 논제 검사 `awkward_issue`(12-14), W4A16 본체·vLLM 경로 재시험·도커 배포(12-15), 앱의 "↻ 다시 추천" 버튼(앱 1차 화면) |

12-15 [팀원] 표시 근거: 서버 배포 기록(`~/josun_deploy/배포기록.tsv`, 12-15 13:58 배포)과 같은 배포 폴더의 승인 기록(승인자 "현경"). 서버는 공용 계정이라 파일만으로 작업자를 확정할 수는 없다.

## 흐름: 판단 → 뉴스 → 생성 → 검수 → 응답 (`ft/qg_service.py`의 `QGService.recommend`)

```mermaid
flowchart TD
    A["학생 요청 + 현재 카테고리 (+ student_id)"] --> B["① 판단: 어댑터 끔<br/>keyword·category·news·difficulty"]
    B -->|뉴스 필요| C["② 뉴스 MCP search_news<br/>최근 3일 → 7일 → 14일"]
    B -->|뉴스 불필요| D["③ 생성: 어댑터 켬<br/>논제 2개"]
    C -->|관련 기사 있음| D
    C -->|관련 기사 부족| G["일반 논제로 대체<br/>+ 안내 멘트"]
    G --> D
    D --> E["④ 검수: 코드 검사 + 꼬인 문장 + 원본 A.X + 중복"]
    E -->|떨어짐| D
    E --> F["⑤ 응답: 논제 2개 + 출처(제목·부처·날짜·링크)는 코드가 붙임"]
```

1. **판단**(`judge.py`, `prompts/judge.txt`): 어댑터를 끈 원본 A.X가 키워드·카테고리·뉴스 필요 여부·난이도를 JSON으로 낸다. 코드 규칙으로 카테고리 전환, 고정 안내 멘트, 요청에 없는 지어낸 키워드 제거, 직전 키워드 이어받기를 한다.
2. **뉴스**(`policy_news.py`, `news_mcp_server.py`, `news_client.py`): 정책브리핑 정책뉴스 API를 MCP 도구 `search_news`로 부른다. 최근 3일 → 7일 → 14일로 넓히며, 키워드 낱말 2개 이상이 들어 있는 기사만 관련 기사로 본다. API가 실패하면 캐시를 쓴다.
3. **생성**(`ft/qg_format.py`): 어댑터를 켜고 학습 때와 같은 템플릿 "카테고리 / 키워드 / (기사 제목·요약)"으로 `1. …` `2. …`를 받는다.
4. **검수**: `topic_filters.check`(형식·확인된 사실 오류·민감 주제) → `awkward_issue`(꼬인 문장, 12-14 팀원) → 원본 A.X(뻔함·비문·사실 오류) → 두 논제 중복 → 이미 보여 준 논제와 중복. 하나라도 걸리면 그 논제를 버리고 다시 생성한다.
5. **응답**: 논제 2개와 출처를 JSON으로 준다. 관련 기사로 2개를 못 채우면 "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요." + 일반 논제 2개.

## 학습 데이터 1,100행 (`data/학습용_논제_통합_1100.csv`)

- 일반 1,000 + 기사 100, 카테고리 5개 × 220행. 열: 카테고리·키워드·기사 제목·기사 요약·논제1·논제2(행마다 논제 2개).
- **내가 외부 LLM으로 만들고 표본을 읽어 검토했다.** 처음에는 A.X가 스스로 만들게 하려 했지만 문제 논제가 절반 안팎이라 접었다(개발과정 5·6장).
- 기사 100행의 입력(제목·요약)은 정책브리핑 90일 치 기사에서 카테고리마다 20개씩 골랐다(`build_news_examples.py`, 로컬에만 있음). 민감한 기사와 행정·통계성 기사는 뺐다.
- 키워드: 키워드가 빈 행 298개 = 일반 220 + 기사 78. 즉 **기사 100행 중 22행은 키워드가 있다**(서버 `runs/ax_qg_v1/data_check.json`).
- 거르거나 고치지 않고 형식 검사만 했다(문제 0건, 비슷한 쌍 55개 중 완전 중복 0).
- 판단 평가셋(`devset.jsonl`, `judge_extra.jsonl`)과 책문 72문항은 학습에 넣지 않았다.

## QLoRA 학습 (step 60, `ft/train_qlora.py`)

| 항목 | 값 |
|---|---|
| 방법 | 원본 NF4(double quant) + LoRA r16 / alpha 32 / dropout 0.05, q·k·v·o·gate·up·down |
| 설정 | lr 2e-4 cosine, 웜업 5%, 배치 4 × 누적 4, 3에폭(186스텝), 15스텝마다 검증, 손실은 답에만 |
| 분할 | 카테고리 × (기사/일반) 층마다 9:1 → 학습 990 / 검증 110, seed 42 |
| 결과 | 검증 손실 최저 **step 60(1.505)** → 최종 어댑터. 학습 4.8분(RTX 4090) |

![QLoRA 학습·검증 손실](runs/ax_qg_v1/loss_curve.png)

step 60 뒤로 학습 손실은 계속 내려가지만 검증 손실은 다시 올라서(과적합) checkpoint-60을 최종 어댑터로 골랐다(`runs/ax_qg_v1/결과_보고.md` 2장). 그림 만들기: `python ft/plot_loss.py`.

## 서비스 적재: 원본 한 벌 + 어댑터 켜고 끄기 (`QGService(mode=…)`)

| mode | 어떻게 | 언제 |
|---|---|---|
| `adapter`(기본) | 원본 A.X NF4를 한 번 올리고 어댑터를 켜고 끔(판단·검수 = 끔, 생성 = 켬). 최대 GPU 4.92GiB(4090 측정, `결과_보고.md` 4장) | 4060(8GB) 한 대에서 혼자 돌릴 때 |
| `merged` | 어댑터를 합친 NF4 모델(`merged_nf4`) 하나로 전부. 판단 정확도가 떨어져(카테고리 100% → 95%(75/79, JSON 실패 2건), `judge_merged_nf4.log`) 기본값이 아님 | 생성만 따로 돌릴 때 |
| `vllm`(12-12, 팀원) | 이 프로세스엔 모델을 안 올리고 vLLM(OpenAI 호환)을 HTTP로 부름. 생성 = 어댑터 이름 `qg-lora`, 판단·검수 = 원본 이름 | 서버 166에서 훈장님·평가 LLM과 GPU를 같이 쓸 때(지금 서버 방식) |

판단용 원본과 생성용 모델을 따로 올리면 7B 두 개라 8GB에 들어가지 않고, 병합 모델 하나로 판단까지 하면 판단 정확도가 떨어져서 원본 한 벌 + 어댑터 켜고 끄기를 골랐다(개발과정 11장).

## vLLM·W4A16 서빙과 bf16 비교 (12-15, 팀원)

서버의 vLLM 0.35가 bitsandbytes NF4 즉석 양자화를 지원하지 않아, A.X 본체를 미리 4비트 **W4A16**(그룹 128, 보정 데이터 없이 반올림, lm_head 제외)으로 만들어 vLLM 본체로 쓴다. 바꾸기 전에 같은 판단 81건 + 생성 30세트로 bf16 본체와 비교했다(`ft/eval_vllm.py`, 어댑터 모드 시험과 같은 프롬프트·채점).

| vLLM 본체 | 판단 카테고리 | 판단 뉴스 | 판단 평균 | 생성 2개 | 코드 검사 탈락 | 베낌 | 생성 1세트 |
|---|---|---|---|---|---|---|---|
| bf16 | 81/81 | 80/80 | 0.94초 | 30/30 | 2 | 0 | 0.72초 |
| **W4A16(지금)** | 81/81 | 78/80 | 0.64초 | 30/30 | 1 | 0 | 0.57초 |

- 근거: `runs/ax_qg_v1/eval_vllm_bf16_summary.json`, `runs/ax_qg_v1/eval_vllm_w4a16_summary.json`. 시간은 RTX 4090에서 vLLM 호출만 잰 값이다(뉴스 검색·검수를 포함한 요청 1건 시간이 아님).
- 지금 서버 166은 도커 컨테이너 3개(vLLM, AI 서버 `QG_MODE=vllm`, 훈장님)로 돈다(12-15 13:58 배포). W4A16을 만든 코드와 배포 설정은 서버에만 있음(팀원 배포).

## U9 꼬인 논제 검사 (12-14, 팀원)

- 앱 점검(U9)에서 "…전등을 끄는 캠페인처럼 전기 절약을 강제해도 되는가?"처럼 비유가 겹쳐 꼬인 논제가 나왔다. 원본 A.X 검수는 이런 문장을 거르지 못했다.
- `topic_filters.awkward_issue`: "처럼·같이·듯이" 앞에 목적어가 있는 관형절이 또 붙은 꼴을 탈락시키고, 서비스 검수에 넣어 떨어지면 다시 뽑는다(`0588856`). 학습용 논제 2,200개·서비스 시연 논제 중 이 검사에 걸리는 것 0개로 시험했다.
- 한 가지 꼴만 잡는 규칙이라 다른 꼴의 비문은 여전히 통과할 수 있다.

## 멀티턴 기억 (서버 메모리)

| 칸 | 내용 |
|---|---|
| category | 직전 카테고리 |
| keyword | 직전 키워드 |
| interests | 최근 키워드 5개 |
| shown | 지금까지 보여 준 논제 전부 |

- 같은 카테고리에서 주제 없는 요청("다른 거 줘", 앱의 "↻ 다시 추천")이면 직전 키워드를 이어받고 "기억해요: {카테고리}에서 {키워드} 논제 요청"을 붙인다. 이어받기는 모델이 아니라 코드가 한다.
- 카테고리가 바뀌었는데 주제가 없으면 이어받지 않고 새 카테고리의 일반 논제를 준다. 이미 보여 준 논제는 어느 경우든 뺀다.
- `POST /qg/reset`으로 그 학생 상태를 지운다. 서버를 다시 켜면 모두 사라진다.
- 시험: 한 학생 4턴(`runs/ax_qg_v1/multiturn_demo.jsonl`: 유튜브 → 다른 거 줘 → 과학 → 최신 이슈).

## 결과

### 최종 모델 결과

| 무엇 | 결과 | 조건 | 근거 |
|---|---|---|---|
| 서비스 형식 | 0/30 → **30/30** | 파인튜닝 전(원본 NF4) → 후(원본 NF4 + 어댑터), 같은 30세트·탐욕 디코딩 | `runs/ax_qg_v1/eval_before_after.md` |
| 코드 검사 탈락 | 42/54 → **1/60** | 같은 30세트, 논제 수 기준. 전은 서비스 형식을 안 지켜 긴 출력에서 논제 제목 54개를 뽑아 셈 | `runs/ax_qg_v1/eval_before_after.md` |
| 학습 데이터 베낌 | 0 | 띄어쓰기 빼고 완전 일치 | `runs/ax_qg_v1/eval_before_after.md`, `eval_vllm_*_summary.json` |
| 판단 정확도(어댑터 모드) | 카테고리 81/81, 관점 18/19, 뉴스 80/80, 난이도 81/81, 생활 소재 80/81, 평균 0.49초 | 판단 평가셋 81건 | `runs/ax_qg_v1/judge_base_nf4.log` |
| 판단 정확도(지금 서버 W4A16) | 카테고리 81/81, 관점 19/19, 뉴스 78/80, 난이도 81/81, 생활 소재 80/81, 평균 0.64초 | 같은 81건 | `runs/ax_qg_v1/eval_vllm_w4a16_summary.json` |
| 기사 논제 읽어 본 품질 | 20개 중 2~3개 어색, 양자화 전후 눈에 띄는 차이 없음 | 기사 10세트(논제 20개), 병합 bf16·병합 NF4 각각 | `runs/ax_qg_v1/결과_보고.md` 3장 |
| 속도 | 생성 1세트 0.57초(W4A16, vLLM 호출만) / 0.59초(어댑터 모드) / 요청 1건 1.3~2.3초(어댑터 모드, 판단·검수 포함) | RTX 4090 | `eval_vllm_w4a16_summary.json`, `eval_before_after.md`, `결과_보고.md` 4장 |
| GPU | 최대 4.92GiB(어댑터 모드) | RTX 4090에서 측정 | `runs/ax_qg_v1/결과_보고.md` 4장 |

### 개발 중 방향을 바꾼 근거 (최종 모델 숫자 아님)

- **45%·50%·57%** 는 파인튜닝 **전**, 학습 데이터를 모델이 스스로 만들 수 있는지 엄격한 기준으로 본 **초기 시험(12-08)** 에서 나온 **문제 논제 비율**이다: A.X 68/150(45%), Qwen3-14B 4비트 70/140(50%), A.X + 자체 검수 60/105(57%). 판정은 AI 도구(Claude Code)가 엄격한 기준으로 했다.
- 어느 모델로도 문제 논제가 절반 안팎이라 **A.X 자체 생성을 접고 내가 외부 LLM으로 학습 데이터를 만드는 쪽으로 바꿨다**(개발과정 6장). 같은 때 학생에게 주는 논제를 5개에서 2개로 줄였다.
- 이 엄격한 기준은 개발과정 6~7장에서 너무 엄격하다고 보고 느슨한 기준(뻔함·비문·사실 오류만)으로 바꿨다. 그래서 이 숫자는 **최종 모델의 불량률로 읽으면 안 된다.** 최종 모델 숫자는 위 표다.
- 원자료(문제 논제 판정 목록)는 로컬 작업 기록에 있고 저장소에는 없다.

### 한계

- **원본 A.X 검수는 어색한 문장을 실제로 거르지 못했다.** 12-09 시험에서 한 번도 거르지 않았고("우주 쓰레기를 청소하기 위해 다른 나라가 만든 쓰레기를 청소해도 되는가?"도 통과), 12-14 앱 점검에서도 꼬인 논제(U9)가 나왔다. 실제로 거르는 것은 대부분 코드 검사다(`결과_보고.md` 판단 10, 개발과정 17장).
- **W4A16에서 뉴스 판단 2건이 틀렸다.** "프로야구 비디오 판독 확대", "축구 VAR 판정 확대"처럼 스포츠 판정 요청에 뉴스를 불렀다(`eval_vllm_w4a16_summary.json`의 `judge_fails`).
- 판단 평가셋 81건은 판단 프롬프트를 고칠 때 보던 셋이라, 처음 보는 요청에 대한 정확도는 아니다.
- 논제를 읽어 본 품질은 병합 bf16·병합 NF4 기준이다. 지금 서버의 W4A16 본체로 만든 논제를 읽어 비교한 기록은 없다.
- 시간은 모두 RTX 4090 값이다. 4060(8GB)에서는 재지 못했다.

## 예시 입출력

`runs/ax_qg_v1/service_demo_adapter_latest.jsonl` 첫 줄(실시간 뉴스, 2026-12-09 실행).

- **요청**: 카테고리 `사회`, "최신 이슈에 기반한 논제를 추천해줘"
- **논제**
  1. 의사가 부족한 지역에 의사를 의무적으로 배치하는 것은 정당한가?
  2. 의사가 부족한 지역에 의사를 보내기 위해 의대 정원을 늘려야 하는가?
- **출처**: 「지역의사지원센터 내년 1월 출범…선발부터 정착까지 전 과정 지원」 · 대한민국 정책브리핑 · 보건복지부 · 2026-12-08

## 파일

| 파일 | 하는 일 |
|---|---|
| `ft/qg_service.py` | 서비스 본체 `QGService` (판단 → 뉴스 → 생성 → 검수, 멀티턴 상태, mode 3가지) |
| `ft/qg_format.py` | 학습·서비스 공용 입력 템플릿 |
| `ft/train_qlora.py` | QLoRA 학습(학습/검증 9:1, 검증 손실 최저 체크포인트 선택) |
| `ft/merge_quant.py` | 어댑터 병합 후 NF4 저장(merged_nf4, 생성만 따로 돌릴 때) |
| `ft/eval_gen.py`, `ft/compare_eval.py` | 학습에 안 쓴 키워드 20 + 기사 10세트 생성 시험, 비교표 |
| `ft/compare_before_after.py` | 파인튜닝 전(원본 NF4)/후(어댑터) 비교표 → `runs/ax_qg_v1/eval_before_after.md` |
| `ft/eval_vllm.py` | vLLM 경로(`QG_MODE=vllm`과 같은 길) 판단 81건 + 생성 30세트 시험(12-15, 팀원) → `runs/ax_qg_v1/eval_vllm_{tag}_summary.json` |
| `ft/plot_loss.py` | 학습·검증 손실 그래프 → `runs/ax_qg_v1/loss_curve.png` |
| `ft/run_service_demo.py` | 서비스 실행 예(카테고리+키워드 3, 최신 이슈 3, `--latest` 실시간 뉴스) |
| `ft/run_multiturn_demo.py` | 한 학생 4턴 멀티턴 시험 |
| `judge.py` | 판단 프롬프트·파서·코드 규칙(서비스가 import) + 판단 평가 |
| `topic_filters.py` | 논제 형식·사실 오류·중복 검사(v3, 느슨한 기준) + 서비스 검수용 꼬인 문장 검사 `awkward_issue`(12-14) |
| `policy_news.py` | 정책브리핑 정책뉴스 API 클라이언트(날짜 범위 수집 → 키워드·카테고리 고르기, 실패 시 캐시) |
| `news_mcp_server.py`, `news_client.py` | 뉴스 MCP 서버(stdio)·클라이언트. 훈장님 에이전트도 같이 쓰도록 MCP로 만듦 |
| `prompts/judge.txt` | 판단 프롬프트 |
| `prompts/system.txt`, `prompts/gen_system.txt`, `prompts/difficulty.txt`, `prompts/topic_rules.txt` | 기준선 서비스 프롬프트, 학습 데이터 생성용 지시, 난이도 지시, 논제 기준(느슨본) |
| `data/학습용_논제_통합_1100.csv` | 학습 데이터(서버 166에서는 `question_gen/` 바로 아래) |
| `devset.jsonl`, `judge_extra.jsonl`, `build_devset.py`, `chips_draft.json` | 판단 평가셋(개발용 40건·50턴 + 애매한 경우 31 = 81건), 만들기 코드, 칩 초안 — **학습에 넣지 않음** |
| `run_baseline.py`, `fake_news.py`, `score.py` | 1차 기준선(프롬프팅만) 실행·자동 채점 |
| `gen_data.py`, `gen_kw.py` | A.X 자체 생성으로 학습 데이터 만들기(이후 중단, 개발과정 5·6장) |
| `개발과정.md` | 개발 과정·시행착오(0~20장) |
| `구현방식_v2.md` | 지금 구현의 자세한 동작(12-15 최종). 12-08 설계 원문은 커밋 `d2a5d3b`판 |
| `runs/ax_qg_v1/` | 학습·시험 결과 요약: `결과_보고.md`, 손실 기록, 시험 요약(`eval_*_summary.json`), 판단 로그, 서비스·멀티턴 실행 결과 |

API 서버(`/qg/recommend`, `/qg/reset`)는 `hayoung/server/`에 있다(요청·응답 예시는 그 README).

## 서버 166에만 있는 것

| 것 | 위치 | 비고 |
|---|---|---|
| **최종 어댑터** (= checkpoint-60) | `~/josun/question_gen/runs/ax_qg_v1/adapter/` | 163MB. vLLM 모드에서도 이 폴더를 `qg-lora`로 올림 |
| 체크포인트 | `runs/ax_qg_v1/ckpt/` | checkpoint-60이 최종 |
| 병합 4비트·bf16 모델 | `runs/ax_qg_v1/merged_nf4/`, `merged_bf16/` | 4.6GB, 14GB |
| 학습 데이터 검사 결과 | `runs/ax_qg_v1/data_check.json` | 1,100행, 키워드 빈 행 298 |
| 시험 원시 출력 | `runs/ax_qg_v1/eval_*.jsonl`, `judge_*.jsonl` | 저장소 규칙(`.gitignore`)상 요약만 올림 |
| 원본 모델 | 허깅페이스 캐시 `skt/A.X-4.0-Light` | — |
| 뉴스 캐시·키 | `news_cache.json`, `.env`의 `POLICY_NEWS_KEY` | 키 파일은 chmod 600 |
| W4A16 본체·만든 코드 | `~/q4eval/A.X-4.0-Light-W4A16`, `~/q4eval/quant.py` | 서버에만 있음(팀원 배포) |
| 도커 배포 설정 | `~/josun_deploy` (`compose/서비스.yml`, 배포기록.tsv) | 서버에만 있음(팀원 배포) |

- 학습 환경: `~/miniconda3/envs/llm-torch` (torch 2.6.0+cu124, transformers 5.20.2, peft 0.21.2, bitsandbytes, mcp 2.3.0)

## 실행 (서버 166)

> 저장소에는 `news_cache.json`과 뉴스 키(`.env`)가 없어서, 키 없이 받으면 뉴스 기능은 동작하지 않는다(서버 166에서 실행하거나 `.env`에 `POLICY_NEWS_KEY`를 넣어야 함).

```bash
cd ~/josun/question_gen
P=~/miniconda3/envs/llm-torch/bin/python

# 서비스 실행 예 (어댑터 모드, 실시간 뉴스: .env 키 필요, 실패하면 news_cache.json)
$P ft/run_service_demo.py --latest          # → runs/ax_qg_v1/service_demo_adapter_latest.jsonl
$P ft/run_multiturn_demo.py                 # → runs/ax_qg_v1/multiturn_demo.jsonl

# 학습·병합·시험 (다시 할 때)
$P ft/train_qlora.py --csv 학습용_논제_통합_1100.csv --out runs/ax_qg_v1   # 저장소에서는 --csv data/학습용_논제_통합_1100.csv
$P ft/merge_quant.py --run runs/ax_qg_v1
$P ft/eval_gen.py --model skt/A.X-4.0-Light --adapter runs/ax_qg_v1/adapter --load-4bit --tag adapter_nf4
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

# vLLM 경로 시험 (vLLM이 떠 있을 때, 주소는 환경 변수 VLLM_URL)
$P ft/eval_vllm.py --tag vllm_w4a16 --news-cache $C
```

서비스로 띄우기(앱이 부르는 AI 서버, `hayoung/server`):
- **어댑터 모드**: `cd ~/josun/server && setsid nohup .venv/bin/python app.py > server.log 2>&1 < /dev/null &` (이 프로세스가 A.X NF4 + 어댑터를 올림)
- **vLLM 모드(지금 서버 방식)**: vLLM에 본체와 어댑터 `qg-lora`(= `~/josun/question_gen/runs/ax_qg_v1/adapter`)를 올린 뒤, AI 서버를 `QG_MODE=vllm`과 `VLLM_URL`(vLLM 주소)로 켠다. 12-15부터는 팀원의 도커 배포(`~/josun_deploy`)로 띄우며, 이 배포 설정은 서버에만 있다.
- 서버 166은 여러 명이 같이 쓴다. 켜고 끄기 전에 팀과 먼저 맞춘다.

코드에서 쓰기:
```python
from news_client import NewsMCP
from qg_service import QGService            # ft/ 를 sys.path에
async with NewsMCP() as news:                # 백엔드 시작 시 한 번
    svc = QGService("runs/ax_qg_v1", news)  # vLLM이면 mode="vllm"(VLLM_URL·QG_LORA_NAME·VLLM_BASE_NAME 환경 변수)
    resp, meta = await svc.recommend("사회", "최신 이슈로 추천해줘", student_id="s1")   # resp: 학생에게 줄 JSON, meta: 판단·검수 기록
```
(`NewsMCP` 사용법은 `news_client.py` 머리말 참고)

## 남은 과제
- **난이도 재학습**: 판단은 난이도(down/keep/up)를 알지만 학습 데이터에 난이도 칸이 없어 생성에 반영 안 됨
- **대화 상태 DB 저장**: 지금은 서버 메모리(재시작하면 사라짐). 메모 유지 범위(세션 한정 / 다음 접속까지)도 미정
- **검수 강화**: 원본 A.X 검수가 실제로 거르지 않음. `awkward_issue`는 한 가지 꼴만 잡음
- **W4A16 본체와 어댑터**: NF4 본체로 학습한 어댑터를 W4A16 본체에 얹어 씀. W4A16으로 만든 논제를 읽어 비교하고, 필요하면 W4A16 본체로 다시 학습
- **4060(8GB) 실제 속도 측정**: 시간은 모두 4090 값
- **학습 데이터 약관 확인**: 학습 데이터를 만든 외부 LLM의 약관상 출력을 모델 학습에 써도 되는지 확인하지 않음
- **예체능 분류 정리**: 앱 탭에서는 예체능을 없앴지만(12-11) 서버·학습 데이터에는 남아 있음
- 보류 중인 결정: 키워드+기사 조합 학습(기사 행 100개 중 키워드 있는 행 22개뿐), 중복 기준 0.5가 쟁점이 다른 쌍까지 걸 수 있음
