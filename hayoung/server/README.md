# 내 기능 3개 API 서버 (문제생성 · 메모봇 · OCR)

앱(브라우저 / 안드로이드 웹뷰)이 제 기능 세 가지를 HTTP로 부를 수 있게 묶은 FastAPI 서버입니다.

| 기능 | 코드(그대로 불러 씀) | 모델 |
|---|---|---|
| 문제생성 | `question_gen/ft/qg_service.py` `QGService(mode="adapter")` | A.X 4.0 Light NF4 + v1 LoRA 어댑터(`runs/ax_qg_v1/adapter`) |
| 메모봇 | `memo/memo_service.py` `MemoService` | 위 A.X 원본을 **같이 씀**(부를 때 어댑터를 끔) |
| OCR | `kohand_ocr.py` `KoHandOCR`, `build_result` (기본, `OCR_ENGINE=kohand`) | [KoHandOCR](https://huggingface.co/gaebalja626/KoHandOCR): PP-OCRv5_mobile_det + 한국어 손글씨 PP-OCRv5_server_rec |
| OCR(예전) | `ocr/page/ocr_service.py` `PhotoOCR(quant="nf4")`, `build_result` (`OCR_ENGINE=axvl`) | A.X 4.0 VL Light NF4 |

- 모델은 서버를 켤 때 한 번만 올립니다. 서버 166(RTX 4090)에서 GPU 약 8GB(문제생성+메모봇 5.4GB, OCR KoHandOCR 최대 2.3GB).
  예전 A.X VL OCR은 7.9GB였습니다.
- GPU를 쓰는 요청은 한 번에 하나씩 처리합니다(`asyncio.Lock`). 동시에 들어오면 차례로 기다립니다.
- **OCR은 별도 프로세스입니다.** `ocr_worker.py`를 OCR 엔진용 파이썬으로 띄우고, 서버와는 JSON 한 줄씩 주고받습니다.
  서버를 켜면 자동으로 같이 켜지고, 서버를 끄면 같이 꺼집니다.
  - `kohand`(기본): `server/.venv_ocr`(paddlepaddle-gpu 3.2.0 + paddleocr 3.8.0). 모델은 처음 켤 때 받아 `server/.cache/`에만 둡니다.
  - `axvl`: `ocr/page/.venv_tf4`(transformers 4.53). A.X VL의 원격 코드가 transformers 5.x와 맞지 않기 때문입니다.
- 두 엔진의 `/ocr` 요청·응답 모양은 같습니다(`ocr.engine` 값과 `ocr.*.attempts` 안의 기록만 다름). 자세한 비교는 아래 [OCR 엔진](#ocr-엔진-kohandocr).
- 대화 상태(문제생성 학생별 기억, 메모봇 세션)는 **서버 메모리에만** 있습니다. 서버를 다시 켜면 사라집니다(DB 저장은 남은 일).

## 실행 (서버 166)

처음 한 번: 공용 환경(llm-torch)은 그대로 두고, 그 위에 fastapi와 anthropic만 더한 가상환경을 만듭니다.

```bash
cd ~/josun/server                       # 저장소의 hayoung/server
~/miniconda3/envs/llm-torch/bin/python -m venv --system-site-packages .venv
.venv/bin/pip install fastapi "anthropic>=2.18"   # anthropic은 메모봇 Claude 단계용. uvicorn·torch·transformers 등은 llm-torch 것을 씀

# OCR(KoHandOCR)용 가상환경: 서버 166의 시스템 파이썬에 ensurepip가 없어 get-pip.py로 pip을 넣음
python3 -m venv --without-pip .venv_ocr
curl -sS -o /tmp/get-pip.py https://bootstrap.pypa.io/get-pip.py && .venv_ocr/bin/python /tmp/get-pip.py && rm /tmp/get-pip.py
.venv_ocr/bin/pip install paddlepaddle-gpu==3.2.0 -i https://www.paddlepaddle.org.cn/packages/stable/cu126/
.venv_ocr/bin/pip install setuptools paddleocr==3.8.0 paddlex==3.8.0 huggingface_hub==2.6.0
```

켜기 / 끄기:

```bash
cd ~/josun/server
setsid nohup .venv/bin/python app.py > server.log 2>&1 < /dev/null &      # 0.0.0.0:8001
#  또는: .venv/bin/uvicorn app:app --host 0.0.0.0 --port 8001             (worker는 1개로만!)
#  저장소 루트에서: uvicorn app:app --app-dir hayoung/server --host 0.0.0.0 --port 8001
grep "적재 결과" server.log             # 세 기능 loaded: true 확인 (약 15초)
.venv/bin/python smoke_test.py          # 연기 시험
kill <app.py 프로세스 번호>              # 끄기(OCR 작업 프로세스도 같이 꺼짐)
```

필요한 것(저장소에 없음, 서버에만 있음): `question_gen/.env`(뉴스 키), `question_gen/runs/ax_qg_v1/adapter/`,
`memo/.env`(사전 키), `memo/team_tools/`, `server/.venv_ocr/`, `server/.cache/`(KoHandOCR 모델, 처음 켤 때 자동으로 받음).
예전 OCR(`OCR_ENGINE=axvl`)로 돌릴 때만: `ocr/page/.venv_tf4/`, `ocr/page/models/ax4vl_light`.

환경 변수(선택): `QG_RUN_DIR`(어댑터 run 폴더), `NEWS_OFFLINE=1`(뉴스 API 대신 저장된 캐시만),
`OCR_ENGINE=kohand`(기본) / `axvl`(예전 A.X VL), `OCR_PYTHON`(OCR용 파이썬, 기본은 엔진에 맞춰 `.venv_ocr` 또는 `ocr/page/.venv_tf4`),
`LOAD_QG=0` / `LOAD_MEMO=0` / `LOAD_OCR=0`(그 기능을 안 올림), `PORT`(기본 8001).

## 엔드포인트

모든 요청·응답은 JSON입니다. CORS는 모두 허용합니다. 잘못된 입력은 400, 모델이 안 올라간 기능은 503, 20MB 넘는 요청은 413.

| 메서드 | 경로 | 하는 일 |
|---|---|---|
| GET | `/health` | 서버·모델 상태 |
| POST | `/qg/recommend` | 논제 2개 추천 |
| POST | `/qg/reset` | 그 학생의 문제생성 기억 지우기 |
| POST | `/memo/sessions` | 메모봇 세션 시작 |
| POST | `/memo/sessions/{id}/ask` | 메모봇에게 질문 |
| POST | `/memo/sessions/{id}/submit` | 답안 제출 → 메모·기록 삭제 |
| GET | `/memo/sessions/{id}/memos` | 지금까지 모은 메모 |
| POST | `/ocr` | 답안 사진(+논제 사진) → 텍스트 |

### GET /health

```json
{"ok": true,
 "models": {"qg":   {"loaded": true, "sec": 5.9, "run_dir": "ax_qg_v1", "news_offline": false},
            "memo": {"loaded": true, "shared_with": "qg", "dict_tool": true},
            "ocr":  {"loaded": true, "sec": 1.5, "engine": "kohand", "quant": "fp32", "gpu_gib": 0.5}},
 "gpu_busy": false}
```

### POST /qg/recommend

`category`는 한글(`자유주제` `사회` `과학` `철학` `예체능`) 또는 영어 id(`free` `society` `science` `philosophy` `arts`, 한글로 바꿔 씀).
`student_id`가 같으면 앞 대화를 기억합니다("다른 거 줘" → 앞 키워드 이어받기, 이미 보여 준 논제 빼기).

```json
{"student_id": "stu_001", "category": "society", "text": "청소년 아르바이트 최저임금에 대한 논제 추천해 줘"}
```

응답 = `QGService.recommend`의 결과 그대로 + `meta.seconds`:

```json
{"category": "사회", "category_changed": false, "message": "",
 "topics": [{"question": "청소년 아르바이트 최저임금을 일반과 다르게 정해야 하는가?",
             "instruction": "자신의 입장을 정하고 근거를 들어 논하시오."},
            {"question": "청소년 아르바이트 시간을 하루 2시간, 주 10시간으로 제한해야 하는가?",
             "instruction": "자신의 입장을 정하고 근거를 들어 논하시오."}],
 "news_sources": [],
 "meta": {"seconds": 1.64}}
```

- 다른 카테고리 주제를 말하면 `category`가 바뀌고 `category_changed: true`, `message`에 안내 문구가 옵니다.
- "최신 이슈로 추천해줘"처럼 뉴스가 필요하면 `news_sources`에 `{title, press, date, url}`가 붙습니다.
  관련 기사로 2개를 못 채우면 `message`가 "관련된 최신 뉴스가 적어서, 일반 논제로 추천했어요."이고 `news_sources`는 비어 있습니다.

### POST /qg/reset

```json
{"student_id": "stu_001"}        →   {"ok": true}
```

### POST /memo/sessions

`mode`: `gwageo`(과거시험, 질문 5번까지. 거절된 질문은 세지 않음) 또는 `seodang`(서당, 제한 없음). `problem`은 지금 논제 글(낱말 뜻 고르기에만 씀).

```json
{"session_id": "exam_123", "mode": "gwageo", "problem": "[문제] 저작권 보호 기간을 늘리는 것은 ..."}
→ {"ok": true, "remaining": 5, "resumed": false}            (서당은 "remaining": null)
```

같은 `session_id`가 이미 있으면 **새로 만들지 않고** 쓴 횟수·메모를 그대로 둔 채 지금 남은 횟수만 돌려줍니다
(앱 재접속·화면 다시 들어오기로 5번 제한이 풀리지 않게). 새로 시작하려면 먼저 `submit` 해야 합니다.

```json
(질문 2번 쓴 뒤 같은 session_id로 다시 시작) → {"ok": true, "remaining": 3, "resumed": true}
```

### POST /memo/sessions/{id}/ask

`MemoService.ask` 결과를 그대로 돌려줍니다. 세션이 없으면 **서당 모드로 자동 시작**합니다.

```json
{"question": "베른 협약이 뭐야?"}
```

```json
{"type": "answer",
 "text": "베른 협약은 문학·예술적 저작물의 보호를 위한 기본 조약으로, 저작물이 외국에서 보호받아야 할 최소 조건을 규정합니다.",
 "headline": "베른 협약은 ...", "body": "", "source": "위키백과",
 "links": ["https://ko.wikipedia.org/wiki/%EB%B2%A0%EB%A5%B8_%ED%98%91%EC%95%BD"],
 "meta": {"...": "판단·조회 기록(화면에는 안 씀)", "seconds": 2.76},
 "remaining": 4}
```

`type`: `answer`(답) · `refuse`(거절, `kind`에 이유) · `not_found`("확실한 정보를 찾지 못했어요.") · `limit`(5번 다 씀).
화면에는 `text`(또는 `headline`+`body`)와 `source`만 쓰면 됩니다.

```json
{"question": "서론을 어떻게 시작하면 좋을까?"}
→ {"type": "refuse", "text": "서론·본론·결론 같은 글의 짜임은 알려 주지 않아요. 궁금한 배경지식을 물어봐 주세요.",
   "kind": "글구조", "meta": {...}, "remaining": 3}
```

### GET /memo/sessions/{id}/memos

```json
{"session_id": "exam_123", "exists": true, "remaining": 3,
 "memos": [{"q": "베른 협약이 뭐야?", "headline": "베른 협약은 ...", "body": "", "source": "위키백과", "at": 1796803964.6}]}
```

### POST /memo/sessions/{id}/submit

```json
→ {"ok": true, "deleted": true}       (이후 memos는 빈 목록)
```

### POST /ocr

안드로이드 네이티브 HTTP(CapacitorHttp)에서 multipart 업로드가 불안정할 수 있어 **base64 JSON**으로 받습니다.

| 필드 | 필수 | 설명 |
|---|---|---|
| `image_b64` | O | 답안 사진. `data:image/jpeg;base64,` 앞부분이 있어도 됨 |
| `topic_image_b64` | | 인쇄 논제 사진 |
| `topic_text` | | 논제를 직접 입력한 경우 |
| `answer_id` | | 결과에 그대로 넣을 id(없으면 시각으로 만듦) |

사진은 서버 임시 폴더에 저장해 읽고 바로 지웁니다. 요청은 20MB까지.

```json
{"image_b64": "data:image/jpeg;base64,/9j/4AAQ...", "topic_text": "[문제] 저작권 보호 기간을 ..."}
```

응답 = `build_result(...)` 그대로(평가 LLM 입력 형식, `ocr/page/PLAN.md` 4장). 두 엔진 모두 같은 모양입니다. 아래는 KoHandOCR:

```json
{"schema": "photo_ocr/0.1", "answer_id": "ans_20261210_121530", "mode": "seodang_photo",
 "status": "ok", "errors": [],
 "topic": {"text": "[문제] 저작권 보호 기간을 ...", "source": "typed"},
 "text": "학교에서 교복을 꼭 입어야 할까? 나는 교복 자율화에 찬성한다. ...",
 "sec": {"topic": 0.0, "answer": 0.34, "total": 0.34},
 "ocr": {"engine": "KoHandOCR (PP-OCRv5_mobile_det + PP-OCRv5_server_rec) / photo_ocr/0.1", "topic": null,
         "answer": {"image": "answer.jpg", "lines": ["..."],
                    "attempts": [{"engine": "kohand", "boxes": 51, "dropped_boxes": 0, "dedup_chars": 0, "sec": 0.34}]},
         "note": "..."},
 "created_at": "2026-12-10T12:15:30+09:00"}
```

읽기에 실패하면 HTTP 200에 `"status": "error"`, `errors: [{"kind": "answer", "code": "EMPTY"|"BAD_IMAGE", "message": "다시 찍어 주세요 …"}]`
(예전 A.X VL은 같은 말 반복 폭주 때 `"RUNAWAY"`도 냄).
앱은 `message`를 그대로 보여 주면 됩니다.

### 앱에서 부르는 예 (JavaScript)

```js
const res = await fetch(`${API}/qg/recommend`, {
  method: "POST", headers: {"Content-Type": "application/json"},
  body: JSON.stringify({student_id: "stu_001", category: "science", text: "우주 탐사 논제 줘"}),
});
const data = await res.json();   // data.topics[0].question
```

## 연기 시험 (`smoke_test.py`)

서버가 켜진 상태에서 `python smoke_test.py [--base http://127.0.0.1:8001]`. 엔드포인트를 한 번씩 부르고(OCR은 `ocr/page/data/t3/T3_2.jpg`)
결과와 걸린 시간을 출력합니다. 하나라도 틀리면 종료 코드 1.

2026-12-10 서버 166 실행 결과(OCR KoHandOCR): **16/16 통과**

| 시험 | 걸린 시간 |
|---|---|
| 상태 | 0.00초 |
| 문제생성 추천(영어 id `society` → 사회) | 1.61초 |
| 문제생성 기억 지우기 | 0.00초 |
| 문제생성 잘못된 카테고리 → 400 | 0.00초 |
| 메모봇 세션 시작(과거시험, 5번) | 0.00초 |
| 메모봇 질문 "베른 협약이 뭐야?" | 1.67초 |
| 메모봇 질문 "서론을 어떻게 시작하면 좋을까?"(거절) | 0.02초 |
| 메모봇 메모 목록 | 0.00초 |
| 메모봇 같은 세션 두 번 시작해도 횟수 유지(remaining 3, resumed true) | 0.00초 |
| 메모봇 다시 시작 뒤에도 메모 그대로(1개) | 0.00초 |
| 메모봇 제출(메모 삭제) | 0.00초 |
| 메모봇 제출 뒤 메모 없음 | 0.00초 |
| 메모봇 제출 뒤에는 새로 시작(remaining 5) | 0.00초 |
| 메모봇 세션 없이 질문(서당 자동 시작) | 0.77초 |
| OCR T3_2.jpg(답안 사진, 논제는 직접 입력) | 0.34초 (예전 A.X VL 1.79초) |
| OCR 잘못된 base64 → 400 | 0.00초 |

따로 확인(12-09, A.X VL 때): 논제 사진까지 보낸 OCR(T3_1 + T4 인쇄 논제) 3.58초, 20MB 넘는 요청 413, CORS 사전 요청(OPTIONS) 허용, 임시 사진 파일 남지 않음,
다른 컴퓨터에서 `http://<서버 주소>:8001/health` 접속됨.

## OCR 엔진 (KoHandOCR)

12-10에 서버 OCR을 A.X VL(VLM)에서 KoHandOCR로 바꿨습니다. VLM은 글자는 잘 읽지만 학생이 틀리게 쓴 맞춤법을
바르게 고쳐 읽는 일이 많았습니다(T3에서 틀린 곳 20개 중 10개). 원고지 스승·평가는 학생이 **쓴 그대로**가 필요합니다.

- 설정: 모델 카드 `read_page.py`와 같음(PP-OCRv5_mobile_det + KoHandOCR `rec/`, 방향 보정·문서 펴기·글줄 방향 분류 끔,
  `text_rec_score_thresh=0.3`). 모델 판은 `kohand_ocr.py`의 `REVISION`으로 고정.
- **맞춤법 교정·사전·언어 모델 같은 후처리는 없습니다.** 모델이 읽은 글 그대로 쓰고, 글상자 정리 두 가지만 합니다.
  1. 줄 정렬: 엔진이 돌려주는 순서는 같은 줄 안에서도 상자 높이가 조금만 달라도 뒤섞입니다(그대로 이으면 T3 CER 19.4%).
     상자를 줄 단위로 묶어 위→아래, 줄 안은 왼쪽→오른쪽으로 다시 잇습니다.
  2. 겹친 글상자 거르기: 다른 상자 안에 거의 다 들어가고(면적 80% 이상) 글도 겹치는 작은 상자는 버리고,
     옆 상자와 겹치면서 앞 글 끝 = 뒤 글 앞인 글자는 한 번만 씁니다(T3_3 "소 / 소통하고" → "소통하고").

T3 빈 종이 손글씨 5장 채점(`eval_ocr_t3.py`, `ocr/page/results/report.md`와 같은 방법, 12-10 서버 166):

| | KoHandOCR (서버, 이 PR) | KoHandOCR (시험, 정리 전) | A.X VL nf4 (예전) |
|---|---|---|---|
| CER(공백 제외) | **1.4%** | 1.6% | 1.5% |
| 틀린 곳 20개: 그대로 / 고쳐 버림 / 잘못 읽음 | **16 / 2 / 2** | 16 / 2 / 2 | 8 / 10 / 2 |
| 한 장당 시간 | 0.34~0.41초 | 0.28초 | 1.79초 |
| GPU | 최대 2.3GB | 2.3GB | 7.9GB |

```bash
.venv_ocr/bin/python eval_ocr_t3.py --direct                # 서버 없이 KoHandOCR 직접
.venv/bin/python eval_ocr_t3.py --base http://127.0.0.1:8001  # 켜 둔 서버의 /ocr로
```

**사진 크기 회귀 시험**(`ocr_size_check.py`, 12-14 앱 QA B3): T3 5장을 앱처럼 긴 변 2000·3000px로 줄이거나 원본 그대로 보내
줄 수·글자 수·CER·가장 길게 빠진 구간을 비교합니다. 기대값은 `ocr/page/data/t3_size_expected.json`, 원본에서 줄이 빠지면 종료 코드 1.

```bash
python ocr_size_check.py --base http://127.0.0.1:8001
```

12-14 측정: 2000px은 5장 모두 한 줄 안팎이 빠지고(15~60자), 3000px도 T3_3(25자)·T3_5(15자)가 빠집니다. 원본은 5장 모두 빠짐 없음.
글줄 찾기 모델이 사진 크기에 민감해서(2000px을 4000px로 키우면 4장은 살아나지만 T3_4는 오히려 27자가 빠짐) 크기 하나로는 안전하지 않습니다.
→ 그래서 `kohand_ocr.py`가 받은 크기 + 긴 변 3000 + 4000(받은 것보다 클 때만 키움)으로 읽고 글자가 가장 많은 결과를 씁니다(12-14). 고른 긴 변은 응답 `ocr.answer.read_side`.
배포 전에는 `--simulate`로 흉내 냅니다(12-14 시뮬레이션: 2000·3000px·원본 15건 모두 줄 빠짐 없음, 한 장 읽기 최대 0.63초).

**알려진 한계**
- 애매한 글씨는 바른 글자로 읽을 수 있습니다. T3에서 20개 중 2곳("생각햇다"→"생각했다", "바램"→"바람").
  후처리가 아니라 인식 모델이 학습에서 익힌 습관이라 설정으로 끌 수 없습니다. 확인·수정 화면에서 학생이 고칩니다.
- 글자를 다른 글자로 잘못 읽는 경우가 남아 있습니다(예: "몇일 만에"→"몇일 안에", "책임을 질"→"책임을 걸", 줄 끝 "=" 같은 잡음).
- 글줄 찾기(PP-OCRv5_mobile_det)는 추가 학습하지 않은 공식 모델입니다. 한 줄이 여러 상자로 나뉘거나 겹쳐 잡힐 수 있고,
  위 정리로 대부분 맞추지만 줄이 크게 기울면 순서가 틀릴 수 있습니다.
- 시험은 빈 종이 손글씨 5장뿐입니다. 원고지 칸, 비스듬하거나 어두운 사진, 인쇄 논제 사진은 따로 채점하지 않았습니다.

## 한계 · 남은 일

- 대화 상태는 서버 메모리에만 있음 → 서버를 다시 켜면 사라짐. 앱 연결이 굳으면 DB로 옮김.
- 요청은 GPU에서 하나씩 처리 → 여러 학생이 동시에 쓰면 기다리는 시간이 늘어남.
- 인증이 없음. 공개 인터넷에 열기 전에 키·토큰 검사를 붙여야 함.
- 4060(8GB)에서는 문제생성·메모봇(5.4GB) + OCR(KoHandOCR 최대 2.3GB)이 빠듯함 → 4060에서 실제로 함께 올려 확인해야 함.
