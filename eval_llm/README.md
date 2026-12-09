# 평가 LLM (A.X 4.0 Light 파인튜닝)

학생 글을 항목별로 채점하는 평가 LLM이다. 공개 모델 **A.X 4.0 Light**(`skt/A.X-4.0-Light`, 7B)에 **LoRA 어댑터**를 얹어 만들었다.
어디서 어떻게 만들었는지는 [파인튜닝_과정.md](파인튜닝_과정.md), 시험 결과 전체는 [results/파인튜닝_결과_정리.md](results/파인튜닝_결과_정리.md)에 있다.

## 한눈에 보기

| | 프롬프팅만 (기준선) | **파인튜닝 (이 폴더)** |
|---|---|---|
| 합격 항목 (시험 100편) | 0개 | **2개** (글 구조의 완결성, 주제의 명료성) |
| 판정 실패 (주제의 명료성) | 35% | **2%** |
| 판정 실패 (프롬프트 독해력) | 75% | **15%** |
| 글 한 편 평가 시간 (단독 실행) | 77.5초 | **49.5초** |
| 교사끼리 일치를 100으로 한 점수 (10개 항목 평균) | 35.0 | 37.2 |

**솔직한 평가:** 형식을 안정적으로 내고(판정 실패 감소) 구조·주제 항목이 좋아졌지만, 전체 점수는 35 → 37로 크게 오르지 않았다. 일관성·구체성·단어 사용·문장 표현은 아직 사람 점수와 거의 맞지 않는다. 항목마다 쓸지 말지는 아래 표를 따른다.

## 항목별로 어떻게 쓰나

| 항목 | 사용 방법 | 근거 |
|---|---|---|
| 글 구조의 완결성 | **이 모델** | 합격 (QWK 0.44, 재현 1.00) |
| 주제의 명료성 | **이 모델** | 합격 (QWK 0.73, 재현 1.00) |
| 프롬프트 독해력 | 이 모델 + 재시도 | QWK 0.41, 판정 실패 15% |
| 문법의 정확성 | **맞춤법 API(바른)** | 교사 문법 라벨이 띄어쓰기 등을 틀리게 채점해서 LLM 판정은 쓰지 않음 |
| 사고의 창의성 | 코드 규칙(기본 2점, 구성 3항목이 모두 3점이면 3점, 평균 1.5 미만이면 1점, 1.0 미만이면 0점) | 파인튜닝 대상에서 제외 |
| 구조의 일관성, 설명의 구체성, 단어 사용 | 점수보다 조언 용도 | QWK 0.1 안팎 |
| 문장 표현, 문단 내 구조 | 보류 | 모델이 점수를 한 가지로만 내거나(문장 표현) 시험 표본이 적음(문단 내 구조) |

## 폴더 구성

```
eval_llm/
├─ adapter/            LoRA 어댑터 (adapter_model.safetensors 161MB, Git LFS)
├─ pipeline/           평가 프롬프트·점수 코드 (모델이 이 프롬프트로 학습됨 → 글자 그대로 써야 함)
│  ├─ app_eval.py      훈장님 서버가 부르는 실행기(JSON 입력 → 평가 결과)
│  ├─ eval_test/       pipeline_v7.py(프롬프트·검사·점수), run_v7.py(시험 실행), metrics_v4.py(지표)
│  └─ tools/           structure_judge.py(3-5), split_sentences.py(문장 분리), mattr.py
├─ scripts/            학습·병합 코드, Ollama Modelfile, 학습/검증 분할 코드
└─ results/            시험 결과 정리, 모델별 지표, 학습 요약(손실 곡선)
```

## 앱에서 쓰는 법

**1. 모델 준비** (어댑터 → 실행 가능한 모델). 어댑터만으로는 실행되지 않고 원본 가중치와 합쳐야 한다.

```bash
# 원본에 어댑터를 합친다 (CPU로 가능, bf16 가중치 약 15GB를 메모리에 올림)
python scripts/merge_lora.py adapter/ merged/
# llama.cpp로 GGUF 변환 후 4비트 양자화 (4.4GB, 8GB GPU에서 실행 가능)
python llama.cpp/convert_hf_to_gguf.py merged/ --outtype f16 --outfile ft-f16.gguf
llama.cpp/build/bin/llama-quantize ft-f16.gguf ft-q4_k_m.gguf Q4_K_M
# Ollama에 등록 (scripts/Modelfile.official의 MODEL.gguf를 ft-q4_k_m.gguf로 바꿔서)
ollama create ax4light-ft-main150:q4_k_m -f Modelfile
```

**2. 호출 규칙** (학습과 같아야 점수가 맞는다)
- 프롬프트는 `pipeline/eval_test/pipeline_v7.py`가 만든 것을 **user 메시지 하나**로 보낸다. system 메시지는 쓰지 않는다.
- 채팅 템플릿은 **공식 템플릿**(`<|im_start|><|user|>…<|im_end|><|im_start|><|assistant|>`)이어야 한다. `scripts/Modelfile.official`이 이것이다. 다른 Ollama 배포본(cookieshake 등)의 템플릿은 다르므로 그 모델에 어댑터를 쓰면 안 된다.
- Ollama 옵션: `format: json`, `num_ctx: 8192`, `num_predict: 2500`. 나머지 호출 규칙(온도, 판정 횟수, 검사)은 `pipeline_v7.py`의 `LLM` 클래스 그대로.
- 프롬프트 버전은 `pipeline_v7@b8e7325c7295+split@527c1c0512ef`다(문장 분리기까지 포함한 해시). 프롬프트나 문장 분리기를 바꾸면 이 모델의 점수를 믿을 수 없다.

**3. 훈장님 서버에서 켜기** (연결 코드: `hyeonkyeong/hunjang/hunjang/llm_evaluator.py`)
```bash
ollama list                                   # ax4light-ft-main150:q4_k_m 이 보여야 함
cd hyeonkyeong/hunjang
HUNJANG_EVALUATOR=llm uvicorn api.app:app --host 0.0.0.0 --port 8000    # 또는 params.yaml 의 평가.backend: llm
```
- 앱이 답안을 내면(`POST /submissions`, `eval_json: null`) 서버가 평가 LLM으로 평가 JSON을 만든다. 응답의 `evaluator`가 `llm`이면 평가 LLM, `mock`이면 규칙 기반 목업이다.
- Ollama가 꺼져 있거나 모델이 없으면 `mock(llm 실패)`로 목업이 대신하고 서버 로그에 이유가 남는다.
- 글 한 편에 이 PC(RTX 4060 8GB)에서 약 3분, 서버(RTX 4090)에서 약 1분이 걸린다. 앱의 제출 제한 시간은 30분으로 늘려 두었다.
- 항목별 점수 출처: 평가 LLM 8개, 맞춤법 API(바른) 1개(문법), 코드 2개(분량, 사고의 창의성).
- 같은 글을 시험 때(서버 RTX 4090)와 이 PC(RTX 4060)에서 돌리면 8개 항목 중 7개가 같은 점수였다(1편으로 확인). 장비가 달라 숫자 계산이 조금 달라서 한두 항목이 다를 수 있다.

**4. 이 모델이 학습하지 않은 것**
- 문법(맞춤법): 바른 API를 쓴다.
- 구조 다양성(3-3, 문장 표현의 한 부분), 창의성(3-10): 학습 대상이 아니다. 프롬프팅 결과 그대로이며 점수가 거의 한 가지로 나온다.

## 재현에 필요한 것 (이 저장소에 없음)
- 학습 샘플(1,777개)은 545 글 원문이 들어 있어 이 저장소에 올리지 않았다. 학습 샘플·시험 100편 목록·교사 라벨은 원본 작업 저장소 `josunContest`(`data_finetune/`, `eval_test/`)에 있다.
- 병합된 GGUF(4.4GB)는 용량 때문에 올리지 않았다. 위 1단계로 어댑터에서 만든다.
