# 책문 72문항 데이터 (과거시험 주간 논제)

과거시험 화면의 주간 논제(`app/src/data/sample.ts`의 `WEEKLY_CHAEKMUN` 목업)를 바꿀 책문 72문항입니다.

## 어떤 파일을 쓰면 되나

| 파일 | 누가 쓰나 | 내용 |
|---|---|---|
| **`chaekmun_app.json`** | **앱(과거시험 화면)** | `WEEKLY_CHAEKMUN`과 같은 모양의 72문항 배열. 앱에는 이 파일만 쓰면 됩니다 |
| `chaekmun_typed.json` | 선생님 LLM·평가 쪽 | 원본(유형 태그 판). 문항마다 `problem {id, title, text}`, 제시문·문제, 유형, 출처, 한문 원문, 옛 답안 |
| `chaekmun_typed.csv` | 표로 볼 때 | 위 JSON과 같은 72문항을 한 줄씩 펼친 표(UTF-8 BOM) |
| `make_app_json.py` | 데이터를 다시 만들 때 | `chaekmun_typed.json` → `chaekmun_app.json` |

- 원본 두 파일은 받은 그대로입니다(2026-12-02 판, `meta.count` 72). 유형 태그가 없는 판(untyped)은 쓰지 않았습니다.
- 원본을 고치면 이 폴더에서 `python make_app_json.py`를 실행해 `chaekmun_app.json`을 다시 만드세요(표준 라이브러리만 씀).

## chaekmun_app.json 모양

목업과 필드 이름·구조가 같습니다: `(Topic & { round: number; origin: string; week: string })[]`

```json
{
  "id": "CM-01",
  "round": 1,
  "week": "",
  "origin": "유집, [嚴科法之道], 『백석유고』 · 인조 초(1620년대) · 임금이 낸 문제와 그 답안",
  "text": "[제시문]\n과거는 인재를 뽑는 좋은 제도지만, … 어떻게 바로잡을까?\n\n[문제]\n제시문의 임금은 … 근거로 서술하시오. (800자 내외)",
  "length": 800
}
```

| 필드 | 넣은 값 |
|---|---|
| `id` | `CM-01` ~ `CM-72`. 번호는 원본 `id`(`P01` ~ `P72`)·`no`와 같습니다 |
| `round` | 원본 `no`(1~72, 원본 순서 그대로) |
| `week` | **빈 문자열.** 원본에 주차 정보가 없습니다. 회차별 주차는 앱에서 일정에 맞춰 넣어 주세요 |
| `origin` | 원본 `citation` 그대로(지은이, 작품, 시기, 출제 종류) |
| `text` | 원본 `problem.text`(`[제시문]` + `[문제]`) 끝에 ` (800자 내외)`를 붙인 것. 이미 적혀 있는 P10은 다시 붙이지 않았습니다 |
| `length` | **800.** 원본에 권장 분량 필드가 없어 800자로 넣었습니다(P10은 문제에 "800자 내외"라고 적혀 있음) |

## sample.ts에서 바꿀 곳 (앱 담당 팀원)

앱은 `src` 안의 파일만 타입 검사·번들하므로(`tsconfig.app.json`의 `include: ["src"]`), JSON을 `app/src/data/`로 **복사해서** 씁니다.
이미 `src/data/evalExample.json`을 같은 방식으로 불러 쓰고 있습니다.

1. `hayoung/data/chaekmun/chaekmun_app.json`을 `app/src/data/chaekmun_app.json`으로 복사
2. `app/src/data/sample.ts`의 `WEEKLY_CHAEKMUN` 배열(목업 1문항)을 아래처럼 바꿈

```ts
import CHAEKMUN from './chaekmun_app.json';

// 과거시험 주간 공통 논제: 책문 72문항(hayoung/data/chaekmun/chaekmun_app.json)
export const WEEKLY_CHAEKMUN: (Topic & { round: number; origin: string; week: string })[] = CHAEKMUN;
```

위 타입 선언에 이 JSON을 그대로 넣었을 때 TypeScript 검사가 통과하는 것을 확인했습니다(앱 코드는 고치지 않고 따로 검사).

같이 보면 좋은 곳(이 PR에서는 고치지 않음):
- `app/src/screens/Gwageo.tsx`의 `weeklyTopic()`은 지금 항상 `WEEKLY_CHAEKMUN[0]`(1회)을 돌려줍니다. 주차에 따라 회차를 고르려면 여기를 바꿔야 합니다.
- 같은 화면에 "목업 논제(책문 72종으로 교체 예정)" 문구가 있습니다.
- `text`에는 `[제시문]`과 `[문제]` 사이에 줄바꿈(`\n`)이 들어 있습니다. 지금 화면은 줄바꿈을 공백으로 보여 주므로,
  줄을 나눠 보이려면 그 글 상자에 `white-space: pre-line`이 필요합니다.

## 원본 요약

- 72문항, 9개 영역(시험과 교육 11, 인재와 채용 10, 공정·정의·법 9, 권력·리더십·여론 9, 경제와 돈 9, 과학과 기술 7,
  전쟁·평화·외교 7, 문화·역사·사회 7, 환경·재난·생명 3)
- 글 유형 6가지(`essay_type`): 찬반·옹호논박 13, 원인·결과 분석 12, 비교·대조 12, 비판·평가 12, 대안·목표지향 12, 설명·창의 표현 11
- 옛 답안이 있는 문항 37개(`has_answer`), 추천 문항 26개(`recommended`)
- 현대어 요약과 문제는 새로 쓴 글이고, 한문 원문 출처는 한국고전종합DB 링크(`source_links`)에 있습니다(원본 `meta.notes` 참고).
