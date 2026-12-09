# 훈장님 서버 API 명세 (v1)

앱(안드로이드)이 부르는 FastAPI 서버의 명세입니다. 서버 코드: `hyeonkyeong/hunjang/api/app.py`.

- 기본 주소: `http://<서버>:8000` (시연 때 켜는 서버. 실행법은 README.md)
- 모든 요청·응답은 JSON(UTF-8). 필드 이름은 한국어 대신 영문 snake_case를 씁니다(평가 JSON 안쪽은 평가 LLM 형식 그대로).
- 인증 없음(MVP). 학생은 `student_id` 문자열로 구분합니다.
- 오류 응답: `{"detail": "한국어 설명"}` + HTTP 상태 코드(400 잘못된 요청, 403 허용 안 됨, 404 없음, 409 지금 상태에서 할 수 없음, 422 형식 오류).
- 평가 LLM이 아직 없으므로, 답안을 낼 때 `eval_json`을 비우면 서버의 **목업 평가기**가 평가 JSON을 만듭니다. 평가 LLM이 생기면 같은 자리에 진짜 평가 JSON을 넣으면 됩니다.

---

## 1. 화면 흐름과 API 대응

```
[서당] 논제 받기 → 답안 작성/촬영(OCR) ──POST /submissions──▶ 평가 JSON(목업 또는 평가 LLM)
   └─▶ POST /seodang/sessions ─▶ 훈장님 첫 등장(인사·진단)
        ├─ 학생 채팅 ─────────── POST /seodang/sessions/{id}/messages
        ├─ (항목 고르기 칩) ───── POST /seodang/sessions/{id}/messages  {selected_items:[...]}
        ├─ 구성 스승 도식 수업 ── GET/POST /lessons/{lesson_id}...   (끝나면 자동으로 훈장님 복귀)
        ├─ 글 고치기 → 재평가 ─── POST /seodang/sessions/{id}/revision
        └─ 서당 나가기 ────────── POST /seodang/sessions/{id}/leave
[답안 제출 이력] GET /students/{student_id}/submissions → (서당 답안만) 다시 POST /seodang/sessions
```

## 2. 공통 응답: 세션 턴 (`TurnResponse`)

학생이 무언가를 할 때마다(세션 시작, 메시지, 도식 수업 종료, 재평가) 서버는 같은 꼴로 답합니다.

```json
{
  "session_id": "s_3f2a9c1b",
  "phase": "lesson",
  "persona": "hunjang",
  "messages": [
    {"id": "m_0003", "speaker": "hunjang", "speaker_name": "훈장님", "text": "어서 오게. 자네 글을 찬찬히 읽어 보았네. …", "ts": "2026-12-09T13:58:01+09:00"}
  ],
  "ui": {"mode": "chat"},
  "lesson_plan": {
    "mode": "required",
    "lessons": [
      {"lesson_id": "L1", "teacher": "expression", "teacher_name": "표현 스승", "items": ["문법의 정확성"], "status": "done"},
      {"lesson_id": "L2", "teacher": "hunjang", "teacher_name": "훈장님", "items": ["사고의 창의성"], "status": "active"}
    ]
  },
  "scores": [
    {"item": "문법의 정확성", "area": "표현", "score": 1, "label": "중", "measured": true}
  ]
}
```

| 필드 | 뜻 |
|---|---|
| `messages` | **이번 턴에 새로 생긴** 말풍선만(시간 순). 지난 말풍선은 `GET /seodang/sessions/{id}`의 `messages`에 전부 있음 |
| `speaker` | `student`(학생 자신이 보낸 말을 되돌려 줌) · `hunjang`(훈장님) · `expression`(표현 스승) · `structure`(구성 스승, 이이 선생) · `manuscript`(원고지 스승). 앱은 이 값으로 캐릭터 그림·이름표를 바꿉니다. 표현 스승의 말풍선은 실제로는 훈장님 에이전트가 만들지만 학생에게는 표현 스승으로 보여야 합니다 |
| `persona` | 턴이 끝난 시점에 학생 앞에 있는 스승 |
| `phase` | `ready`(수업 계획을 알리고 학생의 '네'를 기다림) · `lesson`(수업 중) · `choosing`(학생이 수업 항목을 고르는 중) · `structure_lesson`(구성 스승 도식 수업 화면) · `revision_offered`(수업 끝, 글 고치기 권함) · `ended`(서당 종료) |
| `ui.mode` | 앱이 띄울 화면. 아래 표 |
| `lesson_plan` | 진단 결과와 수업 진행 상태(진단 전에는 `null`). `mode`: `required`(1점 이하 항목 수업) · `choice`(1점 이하가 없어 학생이 고름) · `perfect`(모든 항목 3점) |
| `scores` | 평가 JSON의 항목별 점수. `label`: 0=하, 1=중, 2=상, 3=최상 |

### `ui.mode` 값

| mode | 앱이 할 일 | 함께 오는 값 |
|---|---|---|
| `confirm_start` | 훈장님이 부족한 항목과 수업 순서를 알린 뒤. 버튼 하나(`confirm_label`, 예: "네, 배우겠습니다"). 누르면 `messages`에 `{"text": "네"}`를 보냄 → 첫 수업 시작. 학생이 다른 말을 보내도 수업이 시작됨(required 모드에서만, choice는 고르기가 곧 시작) | `confirm_label`, `lessons: [{"lesson_id", "teacher_name", "items"}]` |
| `chat` | 채팅 입력창 | - |
| `choose_items` | 항목 고르기 칩(여러 개 선택 + "고르기" 버튼). 고른 것을 `messages`의 `selected_items`로 보냄. 아무것도 안 고르고 보내도 됨(수업 없이 마침) | `candidates: [{"item", "area", "score", "label"}]` |
| `structure_lesson` | 구성 스승 도식 수업 화면으로 전환 | `lesson_id`, `view`(5절) |
| `revision_offer` | 버튼 둘: "글 고치기"(→ 글 고치기 화면 → `POST .../revision`) / "서당 나가기"(→ `POST .../leave`) | `essay_text`(원래 글) |
| `reevaluated` | 재평가 결과 화면(점수 비교). 수업은 다시 열리지 않음 | `before`, `after`(항목별 점수), `new_submission_id` |
| `ended` | 서당 종료. "답안 제출 이력으로" 버튼 등 | - |

---

## 3. 답안 제출 이력

### `POST /submissions` 답안 내기
```json
{
  "student_id": "stu_001",
  "source": "seodang",
  "input_method": "typed",
  "topic": {"id": "T-0001", "text": "제시문 (가)와 (나)의 관점을 비교하고 … (800자 내외)"},
  "text": "인공지능이 빠르게 발전하면서 …",
  "eval_json": null,
  "parent_id": null
}
```
- `source`: `seodang`(서당) · `gwageo`(과거시험)
- `input_method`: `typed`(직접 작성) · `ocr`(촬영)
- `eval_json`: 평가 LLM의 평가 JSON. `null`이면 목업 평가기가 만듭니다.
- `parent_id`: 고친 글이면 원래 답안 id(보통은 `/revision`이 알아서 채움)

응답 `201`:
```json
{"submission_id": "sub_000012", "created_at": "2026-12-09T13:57:40+09:00", "eval_json": {…}, "scores": [{"item": "문법의 정확성", "area": "표현", "score": 1, "label": "중", "measured": true}], "evaluator": "mock"}
```

### `GET /students/{student_id}/submissions` 이력 목록
```json
{"submissions": [
  {"submission_id": "sub_000013", "parent_id": "sub_000012", "kind": "revision", "source": "seodang", "input_method": "typed",
   "topic_text": "제시문 (가)와 …", "text_preview": "인공지능이 빠르게 …", "created_at": "…",
   "area_avg": {"표현": 2.0, "구성": 2.25, "내용": 2.0}, "can_take_to_seodang": true}
]}
```
- 최신이 위. `kind`: `original`(처음 낸 답안) · `revision`(서당에서 고쳐 재평가받은 답안)
- `can_take_to_seodang`: 과거시험 답안은 항상 `false`(공정 경쟁)

### `GET /submissions/{submission_id}` 답안 하나(원문·평가 JSON 전체)

---

## 4. 서당 세션(훈장님)

### `POST /seodang/sessions` 서당 수업 시작
```json
{"submission_id": "sub_000012"}
```
- 과거시험 답안이면 `403 {"detail": "과거시험 답안은 서당에 가져갈 수 없습니다."}`
- 응답 `201`: `TurnResponse`. 훈장님의 첫 인사, 부족한 항목과 수업 순서 안내까지만 옵니다(평가 JSON이 나온 뒤 처음 등장). required 모드면 `phase: ready`, `ui.mode: confirm_start`, 모든 수업 `status: pending`. 학생이 "네"를 보내야 첫 스승이 들어옵니다.

### `POST /seodang/sessions/{session_id}/messages` 학생이 말하기
```json
{"text": "'할수'는 '할 수'로 띄어 써야 하는군요. 고쳐 보면 '해결할 수 있다'입니다."}
```
항목 고르기(`ui.mode = choose_items`)일 때:
```json
{"text": "", "selected_items": ["문장 표현의 적절성", "설명의 구체성"]}
```
응답: `TurnResponse`. `phase`가 `structure_lesson`·`ended`일 때는 `409`.

### `GET /seodang/sessions/{session_id}` 세션 전체 상태
`TurnResponse`와 같은 꼴이되 `messages`가 처음부터 전부, 그리고 `submission_id`, `created_at`이 붙습니다. 앱을 다시 열었을 때 화면 복구용.

### `POST /seodang/sessions/{session_id}/revision` 고친 글 내기 → 재평가
```json
{"text": "고친 글 전체", "eval_json": null}
```
- `phase`가 `revision_offered`일 때만(아니면 `409`). 새 답안이 이력에 `revision`으로 저장되고(`parent_id` = 원래 답안), 재평가 결과만 보여 주고 서당이 끝납니다.
- 응답: `TurnResponse`(`ui.mode = reevaluated`, `phase = ended`)

### `POST /seodang/sessions/{session_id}/leave` 서당 나가기
응답: `TurnResponse`(훈장님 작별 인사, `phase = ended`, `ui.mode = ended`)

---

## 5. 구성 스승 도식 수업

`ui.mode = structure_lesson`이 오면 앱은 도식 수업 화면을 엽니다. 이 수업은 LLM 없이 규칙으로 돌아갑니다(`구성스승_도식수업.ipynb`).

### `GET /lessons/{lesson_id}` 현재 도식
```json
{
  "lesson_id": "g_7c1e",
  "session_id": "s_3f2a9c1b",
  "teacher_name": "이이 선생",
  "ended": false,
  "view": {
    "stage": 0,
    "instruction": "글의 처음과 끝만 보이오. 그 사이를 도형과 글귀로 채워, 이 글의 짜임을 완성해 보시오.",
    "pieces": [
      {"pid": "q", "shape": "terminal", "text": "문제: 인공지능 시대 필요한 능력?", "shape_locked": true, "text_locked": true},
      {"pid": "z", "shape": "terminal", "text": "결론: 판단력이 필요하다", "shape_locked": true, "text_locked": true}
    ],
    "edges": [],
    "options": ["근거: …", "주장: …"],
    "can_build": true
  },
  "shapes": {"terminal": "단말", "rect": "사각형(주장)", "parallelogram": "평행사변형(근거)", "hexagon": "육각형(전제)", "diamond": "마름모(반론)"}
}
```
`view` 필드는 노트북 `LessonSession.view()` 그대로입니다(`stage` 0~4 = 힌트 단계, `options` = 아직 안 쓴 보기 글귀, `edges` = `[{"from", "to", "locked"}]`).

### `POST /lessons/{lesson_id}/actions` 학생 조작
```json
{"op": "place_shape", "args": {"shape": "rect"}}
```
| op | args | 설명 |
|---|---|---|
| `place_shape` | `shape` | 도형 놓기. 응답 `result.pid`에 새 조각 id |
| `remove_piece` | `pid` | 내가 놓은 도형 지우기 |
| `put_text` | `pid`, `text` | 보기 글귀를 도형에 넣기 |
| `clear_text` | `pid` | 글귀 빼기 |
| `connect` / `disconnect` | `a`, `b` | 화살표 a→b 잇기/끊기 |
| `submit` | - | 제출. 틀려도 안내 없음(시도 무제한) |
| `give_up` | - | "잘 모르겠어요" → 다음 힌트. 힌트 4에서 끝 |

응답:
```json
{"ok": true, "result": {"pid": "stu1"}, "view": {…}, "ended": false, "error": null, "turn": null}
```
- 할 수 없는 조작이면 `ok: false`, `error`: 한국어 이유(HTTP 200, 화면은 그대로).
- 수업이 끝나면(`ended: true`) 서버가 결과(`ending`, `hints_used`, `attempts`, `message`=이이 선생 마무리 멘트)를 훈장님에게 넘기고, 훈장님이 이어서 말한 `TurnResponse`를 `turn`에 담아 돌려줍니다. 앱은 마무리 멘트를 보여 준 뒤 채팅 화면으로 돌아가 `turn.messages`를 붙입니다.

---

## 6. 기타

- `GET /health` → `{"ok": true}`
- `GET /version` → 지금 서버의 훈장님 "판"(계보): `{"hunjang_version": "hunjang-v1", "prompt_version": "v1", "llm_backend": "mock", "model": "…", "adapter": null, "params_hash": "…", "registry": {"name": "hunjang", "alias": "champion", "version": null}}`
- `POST /mock/evaluate` `{"topic_text", "text"}` → 목업 평가 JSON(앱 개발·시연용)
- 개발 중에는 `http://<서버>:8000/docs`에서 모든 API를 눌러 볼 수 있습니다(FastAPI 자동 문서).
