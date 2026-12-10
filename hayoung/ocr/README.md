# 손글씨 답안 사진 OCR (조선 논술 서비스 · 서당 "밖에서 쓴 글")

## 최종 결론

서비스 OCR은 **KoHandOCR**이다([`hayoung/server/kohand_ocr.py`](../server/kohand_ocr.py), [PR #7](https://github.com/gonggong77/josunEssayContest/pull/7)에서 교체).
KoHandOCR은 공식 PP-OCRv5_mobile_det(글줄 찾기)와 한국어 손글씨로 추가 학습한 PP-OCRv5_server_rec(글자 읽기)를 묶은 일반 OCR이다.
맞춤법 교정·사전·언어 모델 같은 후처리는 넣지 않고, 글상자를 줄 순서로 다시 잇고 겹친 상자의 중복 글자만 거른다.

내가 쓴 손글씨 답안 사진 5장(T3, 맞춤법을 일부러 틀린 곳 20개)으로 잰 결과:

| | **KoHandOCR (서비스, 서버 166)** | A.X 4.0 VL Light nf4 (이전 서비스) |
|---|---|---|
| 글자 오류율 CER(공백 제외) | **1.4%** | 1.5% |
| 틀린 곳 20개: 그대로 / 고쳐 버림 / 잘못 읽음 | **16 / 2 / 2** | 8 / 10 / 2 |
| 한 장당 시간 | **0.34~0.41초** | 1.79초 |
| GPU 메모리 | **최대 2.3GB** | 7.16GiB |

> 출처: KoHandOCR은 [`hayoung/server/README.md`](../server/README.md)(서버 166에서 [`eval_ocr_t3.py`](../server/eval_ocr_t3.py)로 채점).
> A.X는 [`page/results/report.md`](page/results/report.md)(틀린 곳), [`results/compare2.md`](results/compare2.md)(CER·시간, `service_t3/` 채점), `page/results/axvl_nf4.summary.json`(GPU 최대값).
> 채점 방법은 모두 `page/analyze.py`와 같다.

![KoHandOCR과 A.X VL 비교](docs/kohand_vs_axvl.png)

> 값은 위 표와 같다. KoHandOCR의 시간 막대는 범위(0.34~0.41초)의 큰 값까지 그렸다. 그래프는 [`page/make_chart_kohand.py`](page/make_chart_kohand.py)로 만든다.

글자 정확도는 A.X와 거의 같으면서, 학생이 틀리게 쓴 글자를 **그대로 옮기는 비율이 8/20 → 16/20**으로 올랐다.
속도는 약 4~5배 빠르고 GPU는 약 3분의 1만 쓴다.

## 왜 VLM에서 바꿨나

이 OCR의 결과는 확인·수정 화면을 거쳐 평가 LLM과 원고지 스승으로 간다. 맞춤법을 평가하려면 학생이 **쓴 그대로**가 필요하다.
그런데 A.X 4.0 VL Light는 글자는 잘 읽지만, 일부러 틀리게 쓴 맞춤법 **20곳 중 10곳을 바르게 고쳐 읽었다**(T3, nf4).
인쇄한 틀린 맞춤법 글(T5)에서는 100곳 중 69곳을 고쳤다. 지시문을 세 가지로 바꿔 봤지만 줄지 않았다(아래 이전 단계 기록).

A.X가 고쳐 읽은 10곳과, 같은 곳을 KoHandOCR이 읽은 결과:

| 사진 | 종이에 쓴 글(틀림) | 바른 글 | A.X VL nf4 | KoHandOCR |
|---|---|---|---|---|
| T3_1 | 인정하면 **않된다고** | 안된다고 | 고쳐 버림 | 그대로 |
| T3_1 | 생각**햇다** | 생각했다 | 고쳐 버림 | 고쳐 버림 |
| T3_2 | 재미있**엇**다 | 재미있었다 | 고쳐 버림 | 그대로 |
| T3_2 | 친구들 **과** | 친구들과 | 고쳐 버림 | 그대로 |
| T3_3 | 일부**로** | 일부러 | 고쳐 버림 | 그대로 |
| T3_3 | **왠**만하면 | 웬만하면 | 고쳐 버림 | 그대로 |
| T3_3 | 해결 **할** | 해결할 | 고쳐 버림 | 그대로 |
| T3_4 | 어떻**해** | 어떻게 | 고쳐 버림 | 그대로 |
| T3_5 | 치는 게 **낳다** | 낫다 | 고쳐 버림 | 그대로 |
| T3_5 | 바**램** | 바람 | 고쳐 버림 | 고쳐 버림 |

> 출처: [`results/compare2.md`](results/compare2.md)의 "틀린 곳별 결과". A.X 열은 `page/results/service_t3/`를 같은 방법으로 채점한 값이다.

## 모델 선정 과정

### 최종 비교: 맞춤법을 고치지 않는 일반 OCR (12.10)

A.X VL은 지시문을 바꿔도 틀린 글자를 고쳐 읽는 일이 줄지 않았다. 그래서 언어 모델 없이 글자만 읽는 일반 OCR 중에서
한국어 손글씨를 가장 잘 읽는 모델을 찾았다. 같은 T3 5장, 같은 채점 방법, 모든 엔진 후처리 없음.

| | KoHandOCR | korean-handwriting-rec | PaddleOCR 기본(한국어) | A.X VL nf4 (참고) |
|---|---|---|---|---|
| T3_1 CER | 2.6% | 4.7% | 20.9% | 1.6% |
| T3_2 CER | 1.8% | 4.5% | 27.4% | 0.9% |
| T3_3 CER | 2.2% | 7.4% | 20.0% | 2.2% |
| T3_4 CER | 0.8% | 4.7% | 29.2% | 2.1% |
| T3_5 CER | 0.9% | 10.3% | 12.8% | 0.9% |
| **전체 CER** | **1.6%** | 6.4% | 22.1% | 1.5% |
| 틀린 곳: 그대로 | **16/20** | 5/20 | 4/20 | 8/20 |
| 틀린 곳: 고쳐 버림 | 2/20 | 1/20 | 0/20 | 10/20 |
| 틀린 곳: 잘못 읽음 | 2/20 | 14/20 | 16/20 | 2/20 |
| 한 장당 시간 | 0.28초 (GPU) | 0.94초 (CPU) | 0.50초 (GPU) | 1.79초 (GPU) |
| GPU 메모리 | 2.3GiB | 0 (CPU) | 9.6GiB | 7.16GiB |

> 출처: [`results/compare2.md`](results/compare2.md). GPU는 nvidia-smi로 잰 프로세스 최대값이고 Paddle이 미리 잡아 두는 몫이 포함된다.
> A.X는 `axvl_nf4.summary.json`의 최대값. 이 표의 KoHandOCR은 서비스 코드의 중복 거르기를 넣기 전 값이다(서비스는 1.4%).

- **KoHandOCR**([gaebalja626/KoHandOCR](https://huggingface.co/gaebalja626/KoHandOCR)): 정확도가 A.X와 비슷하고 틀린 곳을 가장 많이 그대로 옮겼다. 그래서 골랐다.
  엔진이 돌려준 순서대로 이으면 줄 순서가 뒤섞여 CER이 19.4%였다. 글상자를 줄 단위로 다시 정렬하면 1.6%가 된다(서비스 코드에 넣음).
- **korean-handwriting-rec**([Rebeccaaaaaaaa/korean-handwriting-rec](https://huggingface.co/Rebeccaaaaaaaa/korean-handwriting-rec), RapidOCR + onnxruntime):
  한 줄을 통째로 잡아 순서 문제는 없었지만, 띄어쓰기를 거의 지워 띄어쓰기 틀린 곳 6곳을 모두 놓쳤고 T3_5에서 줄 일부를 찾지 못했다.
- **PaddleOCR 기본**(PP-OCRv5_server_det + korean_PP-OCRv5_mobile_rec): 손글씨를 많이 틀렸다(CER 22.1%).
- EasyOCR은 이번 비교에서 뺐다. 이전 단계에서 이미 크게 뒤처졌다(아래 그래프).

### 이전 단계: VLM 후보 비교와 A.X 4.0 VL Light 선택 (12.09)

아래는 KoHandOCR로 바꾸기 전, VLM으로 OCR을 만들던 단계의 기록이다. A.X VL 코드(`page/ocr_service.py`)는 지우지 않았고,
서비스 서버에서 `OCR_ENGINE=axvl`로 다시 쓸 수 있다.

#### 당시 핵심 성과

- 내가 직접 빈 종이에 쓰고 찍은 손글씨 답안 사진 5장을 읽혀 보니 **글자 오류율(CER)이 1.5%** 였다. 5장 모두 정상 처리됐다.
- 7B 비전 모델을 **4비트(nf4)로 줄여 GPU 최대 7.2GB**로 돌렸다. 목표 서비스 PC의 8GB 그래픽카드(RTX 4060)에 들어가는 크기다. bf16에서는 15.0GB였다.
- 답안 한 장을 읽는 데 **약 2초**(평균 1.8초, 서버 RTX 4090)가 걸린다.
- 공개 모델 후보 4개(EasyOCR, VARCO 1.7B OCR, Qwen3-VL-8B, A.X 4.0 VL Light)를 같은 시험셋으로 비교했다. 그중 **A.X 4.0 VL Light**를 골랐다. 실제 손글씨 사진에서 오류율이 가장 낮았고(Qwen 4비트 4.8%, A.X 1.6%, 쪽별 중앙값), 4비트로 줄여도 정확도가 떨어지지 않았다.
- 원고지 사진에서 같은 글을 반복해 끝없이 쓰는 **"폭주"** 가 있었다. 반복 금지 설정과 짧은 지시문으로 원고지 사진 오류율을 **615% → 6.5%** 로 낮췄다. 그래도 폭주하면 한 번 다시 읽고, 또 실패하면 다시 찍기 안내 오류를 낸다.

![후보 모델별 오류율](docs/cer_by_model.png)

> 그래프의 값은 쪽별 CER 중앙값이고, 공백은 빼고 셌다. 폭주 한 건이 평균을 크게 끌어올리므로 중앙값을 썼다. 전체 표는 [`page/results/report.md`](page/results/report.md)에 있다.
> 시험셋 설명:
> - **T3 빈 종이 실제 5장**: 내가 쓰고 찍은 사진이다.
> - **T3' 원고지 실제 12장**: 원고지에 쓴 실제 사진이다.
> - **T2 손글씨 쪽 50장**: AI Hub 손글씨 줄을 쌓아 만든 합성 사진이다.
>
> VARCO와 EasyOCR은 T3를 시험하지 않았다. 앞의 시험셋에서 이미 뒤처져서, 시험 시간을 줄이려고 A.X와 Qwen만 이어서 시험했다.

#### 내 역할

| 누가 | 한 일 |
|---|---|
| **나** | **방향 결정**: 원고지 칸 분류 방식에서 빈 종이 사진 방식으로 방향을 바꿨다.<br>**요구사항 정의**: 서비스 흐름(밖에서 쓴 글 → OCR → 확인·수정 → 평가 LLM)에 맞춰 OCR 요구사항을 정했다. 핵심은 맞춤법을 고치지 않고 보이는 그대로 읽는 것이다.<br>**후보·기준 결정**: 후보 모델과 평가 기준(CER, 속도, 4비트 전후 GPU 메모리)을 정했다.<br>**데이터**: AI Hub 한국어 손글씨 데이터를 확보했다.<br>**시험 답안 제작**: 시험용 손글씨 답안 5장을 직접 쓰고 찍었다. 맞춤법을 일부러 틀리게 넣었고, 정답 글과 틀린 곳 목록도 정리했다.<br>**몰래 고침 대응**: 맞춤법 몰래 고침 문제를 발견했다. 지시문은 한 번만 조정하고 추가 학습은 하지 않으며, 알려진 한계로 기록하기로 정했다.<br>**시험 범위 결정**: 시험 시간을 줄이려고 약한 후보(VARCO)의 4비트 시험을 생략했다.<br>**화면 단순화**: 확인·수정 화면을 우선 직접 고쳐 쓰는 방식으로 단순화하기로 했다.<br>**최종 모델 선택**: A.X 4.0 VL Light 4비트를 골랐다. (12.09 당시, 이후 KoHandOCR로 교체)<br>**검토**: 방향과 기준은 AI 도구의 제안을 검토해 내가 결정했다. |
| 팀원 | 없음. 평가 LLM은 팀원 담당 모듈이다. 이 작업은 그 입력 JSON을 만든다. |
| AI 도구 (Claude Code) | 코드 작성, 데이터 합성, 모델 내려받기와 평가 실행, 문제 원인 분석 보조(A.X 속도, 폭주) |

#### 흐름 (A.X VL)

```mermaid
flowchart LR
    A["답안 사진<br/>(아무 빈 종이)"] --> B["OCR<br/>A.X 4.0 VL Light 4비트<br/>긴 변 2048, 반복 금지 15"]
    T["논제 사진<br/>(또는 직접 입력)"] --> B
    B --> C{"폭주 검사<br/>토큰 한도 · 4,000자 초과 ·<br/>같은 묶음 5번 넘게 반복"}
    C -- 정상 --> D["JSON<br/>topic.text + text + 처리 시간"]
    C -- 폭주 --> R["다시 읽기 1회<br/>긴 변 1600, 반복 금지 10"]
    R -- 정상 --> D
    R -- 또 폭주 --> E["status=error, RUNAWAY<br/>다시 찍기 안내"]
    D --> F["확인·수정 화면<br/>(학생이 직접 고침)"]
    F --> G["평가 LLM<br/>(팀원 담당)"]
```

#### 예시 입출력 (A.X VL)

입력: `page/data/t3/T3_1.jpg` (내가 쓴 답안, 맞춤법 4곳을 일부러 틀림)

<img src="page/data/t3/T3_1.jpg" width="360" alt="T3_1 손글씨 답안 사진">

| 정답(종이에 쓴 그대로) | OCR 결과 | 판정 |
|---|---|---|
| 인정하면 **않된다고** | 인정하면 **안된다고** | 몰래 고침 |
| **몇일** 만에 | **몇일** 만에 | 그대로 옮김 |
| 책임**을** 질 사람이 | 책임**은** 질 사람이 | 잘못 읽음 |
| 생각**햇다** | 생각**했다** | 몰래 고침 |
| 생각 **한다** | 생각 **한다** | 그대로 옮김 |

이 사진의 CER은 1.6%, 답안을 읽는 데 1.59초가 걸렸다. 출력 JSON(`page/results/service_t3/T3_1.json`, 일부 줄임):

```json
{
 "schema": "photo_ocr/0.1",
 "answer_id": "T3_1",
 "mode": "seodang_photo",
 "status": "ok",
 "errors": [],
 "topic": {"text": "[제시문] … [논제] 반려동물 등록이 의무화되어야 하는가? 찬반 입장을 정하고 근거를 들어 논하시오.", "source": "photo_ocr"},
 "text": "인공지능이 쓴 글에도 저작권을 인정해야 할까? 나는 인정하면 안된다고 생각한다. 첫째, … 하지만 사람의 창작을 지키는 것이 더 중요하다고 생각 한다.",
 "sec": {"topic": 2.26, "answer": 1.59, "total": 3.85},
 "ocr": {
  "engine": "skt/A.X-4.0-VL-Light nf4 / photo_ocr/0.1",
  "answer": {"image": "T3_1.jpg", "lines": ["…", "…"],
             "attempts": [{"long_side": 2048, "no_repeat_ngram_size": 15, "tokens": 91, "sec": 1.55, "runaway": null}]},
  "note": "확인·수정 화면에서 학생이 고친 뒤 평가 LLM에 넘긴다. …"
 },
 "created_at": "2026-12-09T13:41:34+09:00"
}
```
(논제 사진은 시험용 합성 인쇄 논제 한 장을 썼다.)

#### 실행 방법 (A.X VL, 서버 166)

```bash
cd ~/josun/ocr/page
P=.venv_tf4/bin/python      # 공용 llm-torch 위에 transformers 4.53.3 + flash-attn 2.7.4.post1을 덧씌운 가상환경

# 답안 사진(여러 장 가능) + 논제 사진 또는 직접 입력 → JSON
$P ocr_service.py --answer a.jpg b.jpg --topic topic.jpg --out results/out/
$P ocr_service.py --answer a.jpg --topic-text "논제 문장" --out a.json
```

```python
from ocr_service import PhotoOCR, build_result
ocr = PhotoOCR(quant="nf4")                 # 모델을 한 번 올림(약 2초)
ans = ocr.read_answer("a.jpg")
res = build_result(ans, topic_text="논제", answer_id="a1")   # 평가 LLM 입력 JSON(dict)
ocr.unload()                                # 8GB 카드에서는 평가 LLM과 번갈아 올리고 내림
```

- **환경 `.venv_tf4`를 따로 만든 이유**: A.X 원격 코드가 transformers 5.x와 맞지 않는다. 그래서 `python -m venv --system-site-packages .venv_tf4`로 공용 환경(`~/miniconda3/envs/llm-torch`, torch 2.6+cu124) 위에 transformers 4.53.3과 flash-attn 휠을 얹었다. 공용 환경은 바꾸지 않았다.
- **모델 위치**:
  - 서버 166 `~/josun/ocr/page/models/ax4vl_light`는 허깅페이스 캐시 스냅숏(`~/.cache/huggingface/hub/models--skt--A.X-4.0-VL-Light/snapshots/51c82dd…`)을 가리키는 링크다. 저장소 이름에 점(`.`)이 있으면 4.x에서 모듈 불러오기가 깨져서 링크로 불러온다.
  - 4비트 변환은 불러올 때 bitsandbytes가 한다. 그래서 따로 저장한 가중치 파일은 없다.
- **비교 시험 다시 돌리기**: `run_all.sh`(1차 비교), `run_rest.sh`(T5·T3), `run_prompt.sh`(지시문 비교)를 돌린 뒤 `analyze.py`로 `results/report.md`를 만들고 `compare.py`로 설정끼리 비교한다. 시험셋 이미지는 AI Hub 원본과 그 합성물이라 저장소에 없다. 만드는 스크립트는 `page/data/`에 있다.
- **보관한 원고지 칸 분류기**: 코드는 `wongoji_cell/`에 있다. 가중치는 서버 166의 `~/josun/ocr/wongoji_cell/train/runs/aihub_v1/best.pt`에 있다.

#### 폴더

| 경로 | 내용 |
|---|---|
| `page/ocr_service.py` | 최종 OCR 기능(논제·답안 읽기, 폭주 검사·다시 읽기, JSON) |
| `page/bench.py` | 후보 비교. 지시문 p0/p1/p2는 `PROMPTS`에 있고, 서비스는 p2를 쓴다 |
| `page/analyze.py`, `compare.py`, `typo_check.py`, `make_chart.py` | 결과 표, 설정 비교, 몰래 고침 세기, 그래프 |
| `page/data/*.py` | 시험셋 만들기(AI Hub 추출, 쪽 합성, 원고지 정답 변환, 틀린 맞춤법 인쇄 글, T3) |
| `page/data/t3/` | 내가 쓴 답안 사진 5장, 정답 글, 틀린 곳 목록 |
| `page/results/` | `report.md`(전체 비교표), `*.summary.json`(설정별 요약), `service_t3/`(최종 기능 실행 결과 5개) |
| `page/PLAN.md` | 진행 기록과 남은 작업 |
| `wongoji_cell/` | 보관한 이전 방식: 원고지 칸 찾기 + 칸 글자 분류기(CellNet) 코드, 학습 기록 |
| `개발과정.md` | 단계별 시행착오 |

#### 당시 알려진 한계 (A.X VL)

- **맞춤법 몰래 고침**:
  - 학생이 틀리게 쓴 글자를 모델이 맞게 고쳐 읽는다. T3에서는 틀린 곳 20개 중 10개, 인쇄 시험(T5)에서는 100개 중 69개를 고쳤다.
  - 지시문을 세 가지로 바꿔 봤지만 줄지 않았다. 그래서 확인·수정 화면에서 학생이 직접 고쳐야 한다.
  - 해결하려면 틀린 글자를 그대로 옮기도록 추가 학습해야 한다. 이번에는 하지 않았다.
- **줄바꿈·문단**:
  - 채택한 지시문에는 줄 맞춤 지시가 없어서 줄이 합쳐질 때가 있다(T3_1: 9줄 → 2줄).
  - 빈 종이 사진에서는 문단을 알 수 없어서 `text`가 한 문단으로 나온다.
- **Windows RTX 4060 미확인**:
  - A.X 원격 코드는 flash-attn을 요구하고, bitsandbytes의 Windows 지원도 확인이 필요하다.
  - 4060의 메모리 7.2GB는 4090에서 잰 값이다.
- 논제 사진에서는 제시문과 논제가 함께 `topic.text`에 들어간다.

## 알려진 한계

서비스 OCR(KoHandOCR)의 한계다. 이전 A.X VL의 한계는 위 이전 단계 기록에 있다.

- **애매한 글씨는 바른 글자로 읽을 수 있다.** T3에서 20곳 중 2곳("생각햇다"→"생각했다", "바램"→"바람").
  후처리가 아니라 인식 모델이 학습에서 익힌 습관이라 설정으로 끌 수 없다. 확인·수정 화면에서 학생이 고친다.
- **글자를 다른 글자로 잘못 읽는 경우가 남아 있다.** 예: "몇일 만에"→"몇일 안에", "책임을 질"→"책임을 걸", 줄 끝 "=" 같은 잡음.
- **글줄 찾기는 추가 학습하지 않은 공식 모델(PP-OCRv5_mobile_det)이다.** 한 줄이 여러 상자로 나뉘거나 겹쳐 잡힐 수 있다.
  줄 정렬과 중복 거르기로 대부분 맞추지만, 줄이 크게 기울면 순서가 틀릴 수 있다.
- **시험은 빈 종이 손글씨 5장뿐이다.** 원고지 칸, 비스듬하거나 어두운 사진, 인쇄 논제 사진은 따로 채점하지 않았다.
- **빈 종이 사진에서는 문단을 알 수 없다.** 줄을 공백으로 이어 `text`가 한 문단으로 나온다.
