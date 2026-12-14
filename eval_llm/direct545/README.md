# 평가 LLM direct545 (앱 서빙용 복사본)

545 교사 점수를 A.X 4.0 Light에 직접 배운 평가 모델(교사분포 정답, "direct545 v2")로 학생 글을 채점해 훈장님이 받는 평가 JSON을 만든다.
학습·데이터·게이트 코드의 원본은 이 저장소 밖(`C:/josunContest/direct545`)에 있고, 여기에는 **앱에서 채점하는 데 필요한 것만** 옮겼다(2026-12-12).

## 흐름 (`서빙/평가기.py`)
1. 문장 분리: 저장소 `tools/split_sentences.py`(앱과 같은 분리기)
2. 점수: 4090 vLLM의 LoRA `josun-eval`에 학습 때와 같은 프롬프트(`make_samples.py` v2)를 보내 탐욕 생성 → 점수 자리마다 0~3 토큰 확률의 기댓값 → `판/champion/cutpoints.json` 절단점으로 0~3점
3. 문법 점수: 바른 API 오류 문장 비율 규칙(`params.yaml` 문법규칙). API가 실패하면 모델 점수로 대신하고 `측정조건.문법점수`에 적는다
3b. 구조 보정(2026-12-14, E1): 문단 1개·문장 40개 이상이면 `글 구조의 완결성`·`문단 내 구조의 적절성` 2점 이하(`params.yaml` 구조보정, 근거 `검증_E1/결과.md`). 보정하면 `측정조건.구조보정`에 모델 점수를 남기고 설명에 사유를 준다
3c. 논제 관련 보정(2026-12-15, E2): 같은 vLLM 기본 모델(`skt/A.X-4.0-Light`)에 "이 글이 논제에 대한 답인가"를 물어 '예' 확률이 0.1 이하이거나, 0.3 이하이면서 논제 낱말이 글에 하나도 없으면 `프롬프트 독해력` 1점·`주제의 명료성` 2점 이하(`params.yaml` 논제관련보정, 근거 `검증_E2/결과.md`). `측정조건.논제관련보정`에 남기고, 해당하면 점수가 바뀌지 않은 항목에도 두 항목 모두 설명에 사유를 준다(설명 프롬프트 v4: 그 항목 summary와 '내용' 한줄평에 "논제"가 없으면 다시 쓰게 함). 판정이 실패하면 보정 없이 평가를 낸다
4. 설명: `explain/` (Claude Sonnet 또는 목업, 단어는 한국어기초사전 캐시 `tools/krdict_cache.json`)
5. 조립: `평가JSON.py` → 훈장님 `hunjang/evaljson.validate`를 통과하는 꼴

## 훈장님에서 부르기
훈장님 `hunjang/llm_evaluator.py`가 params `평가.엔진: direct545`이면 이 평가기를 다른 프로세스로 부른다(표준 입력 `{"topic","text","topic_id"}` → 표준 출력 평가 JSON).
- `평가.설명`: `mock`(앱 첫 시험, 2026-12-12) | `claude`(비용 듦)
- `평가.맞춤법`: `api` | `mock`
- `평가.점수`: `vllm` | `mock`(GPU 없이 흐름 시험, 가짜 점수)
- vLLM 주소: 환경 변수 `EVAL_LLM_URL`(없으면 `params.yaml` 서빙.vllm_url)

검사(GPU·인터넷 없이): `python -X utf8 eval_llm/direct545/explain/test_explain.py`, `python -X utf8 eval_llm/direct545/서빙/test_평가기.py`

측정조건 `설명.호출[]`마다 `검사`(통과 / 실패 + `문제` / 통과·단어 뜻풀이 확인 요청: 검사는 통과했고 단어 지적을 사전 뜻풀이와 맞춰 보라고 한 번 더 부름)가 남는다. 설명을 두 번 이상 불렀으면 여기서 까닭을 본다.

혼자 돌려 보기(저장소 루트에서):
```
echo '{"topic":"…","text":"…"}' | python -X utf8 eval_llm/direct545/서빙/평가기.py --점수 mock --설명 mock --맞춤법 mock
```

## 모델
- 어댑터: 4090 `~/josun/finetune/direct545/runs/direct545_soft/best_adapter` (r16, 학습 MLflow 39f47b70, 게이트 e66ab730 초록불)
- 기준: 처음 보는 논제(test_unseen)에서 문법 제외 9개 항목 모델-교사 QWK 평균 0.413 > floor 0.359
- 레지스트리: `josun-eval` 버전 1, 별칭 champion(승인 현경, 2026-12-12). `판/champion/`은 원본 폴더에서 `make -f 평가LLM.mk 판받기`로 받은 절단점·판정보다. champion이 바뀌면 다시 받아 복사한다.
