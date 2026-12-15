# 조선논술대전 안드로이드 앱 (전체 화면)

React + TypeScript(Vite) 화면을 Capacitor로 감싼 안드로이드 앱입니다. 같은 코드를 브라우저에서도 띄울 수 있어 시연 때 대체 화면으로 쓸 수 있습니다.

## 화면
| 메뉴 | 화면 |
|---|---|
| 과거시험(첫 화면) | 이번 주 논제 → 원고지 답안 + 메모봇 → 평가 결과(화원·등급·총평) → 평가 상세보기(항목별 하/중/상/최상, 인용·사유) → 내 위치(상위 %) |
| 서당 | 카테고리 4개 탭 + 논제 도우미 채팅(추천 칩 2개, 논제 한 번에 2개, "↻ 다시 추천"으로 새 2개) → 원고지 작성 또는 📷 촬영(OCR 확인 화면) → 평가 → **훈장님 첫 등장** → 표현 스승·구성 스승(정약용 선생 도식 수업)·훈장님 수업 → 글 고치기 권유 → 재평가 결과 |
| 답안 제출 이력 | 원본·고친 글 모두. 서당 답안만 "이 답안 들고 서당 가기"(과거시험 답안은 불가) |
| 다른 사람 글 | 마감된 회차의 과거시험 답안 목록 → 글 읽기 → ♥ 추천 |
| 설정 | 휴대폰 목업 ↔ 훈장님 서버 전환, 서버 주소, 연결 확인, 로그아웃 |

## 무엇이 진짜고 무엇이 목업인가
| 기능 | 지금 | 붙이는 곳 |
|---|---|---|
| 훈장님 에이전트·재평가·답안 이력 | **훈장님 서버 API v1**(`hyeonkyeong/hunjang/API.md`) 호출. 설정에서 "휴대폰 목업"을 고르면 서버 없이 대본으로 동작 | `src/api/http.ts` |
| 평가 LLM | 서버 목업 평가기(기본) 또는 **파인튜닝한 평가 LLM**(서버를 `HUNJANG_EVALUATOR=llm`으로 켬, `eval_llm/README.md`) / 휴대폰 목업(`평가JSON예시.json` 기반) | 서버 `POST /submissions` (제출·재평가는 제한 시간 30분) |
| 구성 스승 도식 수업 | 서버 `/lessons` (휴대폰 목업은 노트북 규칙을 TS로 옮긴 `src/api/local/diagram.ts`) | - |
| 문제생성 LLM·메모봇·OCR·상위 % | 교체 가능한 목업 | `src/api/services.ts` 함수 안만 바꾸면 됨 |
| 로그인·다른 사람 답안(추천) | 서버 모드에서 로그인 후, 마감된 회차의 과거시험 답안만(API.md 7절). 휴대폰 목업 모드는 안내만 | `src/api/auth.ts` |
| 과거시험 논제 | 목업 1개 | `src/data/sample.ts`의 `WEEKLY_CHAEKMUN`(책문 72종) |

## 처음 한 번 (PC)
Node.js 20 이상과 Android Studio가 필요합니다.
```
cd app
npm install
```

## 브라우저로 보기(가장 빠른 확인)
```
npm run dev        # http://localhost:5173 을 브라우저로 열기(F12 → 휴대폰 크기 보기 추천)
```

## APK 만들기 / 에뮬레이터·폰에서 실행
```
npm run build
npx cap sync android
npx cap open android     # Android Studio가 열리면 ▶ Run (에뮬레이터 또는 USB 연결 폰)
```
명령줄만 쓰려면 `cd android && gradlew.bat assembleDebug` → `android/app/build/outputs/apk/debug/app-debug.apk`

## 훈장님 서버에 붙이기(시연)
1. 서버 켜기: `hyeonkyeong/hunjang`에서 `python -m uvicorn api.app:app --host 0.0.0.0 --port 8000`
2. 앱 **설정 → 훈장님 서버** 선택, 주소 입력
   - 에뮬레이터에서 같은 PC의 서버: `http://10.0.2.2:8000`
   - 실제 폰: 서버 PC의 IP(같은 와이파이), 예 `http://192.168.0.10:8000`
   - 4090 서버: 그 서버의 주소(포트 8000 열려 있어야 함)
3. "서버 연결 확인"을 눌러 `연결됨`이 뜨면 끝

## 폴더
```
src/api/        backend.ts(서버/목업 선택) http.ts(서버 호출) services.ts(문제생성·메모봇·OCR·상위% 목업) local/(휴대폰 목업)
src/screens/    화면들
src/components/ 원고지(Wongoji), 화원(Flower), 메모봇(Memo), 도식 수업(DiagramBoard)
android/        Capacitor가 만든 안드로이드 프로젝트
```
