<div align="center">

<img src="docs/readme/hero.svg" width="100%" alt="조선논술대전 — AI 훈장님과 함께 서당에서 배우고, 과거시험에서 겨루는 논술 학습 플랫폼"/>

### 📜 AI 훈장님과 함께 서당에서 배우고, 과거시험에서 겨루는 논술 학습 플랫폼

<img src="https://img.shields.io/badge/앱-React_+_Capacitor-2F5D62?style=flat-square" alt="앱"/>
<img src="https://img.shields.io/badge/모델-A.X_4.0_Light_+_LoRA_3개-B33A2B?style=flat-square" alt="모델"/>
<img src="https://img.shields.io/badge/에이전트-LangGraph-5A2E22?style=flat-square" alt="에이전트"/>
<img src="https://img.shields.io/badge/서빙-vLLM_·_RTX_4090-C9A227?style=flat-square" alt="서빙"/>
<img src="https://img.shields.io/badge/MLOps-MLflow_·_Docker_Compose-6E6A62?style=flat-square" alt="MLOps"/>

<sub>書堂에서 글을 배우고 · 科擧에서 글로 겨룬다</sub>
▶ <a href="https://www.youtube.com/watch?v=qfXVBATKFz0"><b>30초 서비스 소개 영상</b></a>

<details>
<summary><b>🎬 앱을 열면 나오는 과거길 인트로 보기</b></summary>
<br/>
<img width="320" height="674" alt="intro" src="https://github.com/user-attachments/assets/1d62c3d5-4a37-415d-8be7-20b24071b92a" />
</details>

</div> 
<img src="docs/readme/divider.svg" width="100%" alt=""/>

## 一. 서당 안내 ― 이 서비스는

글을 써도 **어디가 왜 부족한지**, **어떻게 고치면 되는지** 알려 주는 사람이 곁에 없으면 논술은 늘지 않습니다.
조선논술대전은 그 자리를 **AI 훈장님과 두 스승**이 채웁니다. 학생은 두 마당을 오갑니다.

<table>
<tr>
<td width="50%" valign="top">

#### 🏫 서당 ― 배우는 곳
- 분야를 고르고 말로 부탁하면 **논제 2개**를 추천받습니다. "요즘 이슈로"라고 하면 정책브리핑 뉴스로 만듭니다.
- 원고지에 직접 쓰거나, 종이에 쓴 글을 **사진으로** 올립니다.
- **평가 LLM**이 항목별로 채점하면 **훈장님**이 나와 부족한 항목을 진단합니다.
- 항목에 맞는 스승이 수업하고, 끝나면 글을 고쳐 다시 평가받습니다.

</td>
<td width="50%" valign="top">

#### 🏯 과거시험 ― 겨루는 곳
- 조선 **책문 72문항** 가운데 한 문제가 **매주 월요일** 바뀝니다.
- 원고지 답안을 쓰는 동안 **메모봇**에게 배경지식만 물어볼 수 있습니다(5회).
- 결과는 등급·총평·항목별 근거와 **내 위치(상위 %)**로 받습니다.
- 마감된 회차는 **다른 사람의 답안**을 읽고 ♥ 추천할 수 있습니다.

</td>
</tr>
</table>

## 二. 세 스승

<table>
<tr>
<td align="center" width="33%"><img src="app/public/avatars/hunjang.webp" width="120" alt="훈장님"/><br/><b>훈장님</b><br/><sub>진단하고 수업을 이끄는 에이전트.<br/>내용·논리 항목은 근거를 짚고 질문을 던져 직접 가르칩니다.</sub></td>
<td align="center" width="33%"><img src="app/public/avatars/expression.webp" width="120" alt="주시경 선생"/><br/><b>주시경 선생</b> <sub>(표현 스승)</sub><br/><sub>문법·단어 항목.<br/>맞춤법 검사기와 국어사전을 도구로 씁니다.</sub></td>
<td align="center" width="33%"><img src="app/public/avatars/structure.webp" width="120" alt="정약용 선생"/><br/><b>정약용 선생</b> <sub>(구성 스승)</sub><br/><sub>구조 항목.<br/>내 글을 6유형 도식으로 맞춰 보는 퍼즐 수업.</sub></td>
</tr>
</table>

## 三. 과거길 ― 학생이 걷는 길

<div align="center">
<img src="docs/readme/gwageo-road.svg" width="100%" alt="과거길: 一 서당 입문(논제 추천) → 二 원고지에 쓰기(직접 쓰거나 사진으로) → 三 채점(평가 LLM) → 四 스승의 수업 → 五 고쳐 쓰기(재평가) → 六 과거시험(매주 책문)"/>
</div>

<details>
<summary><b>📐 시스템 구성도 펼쳐 보기</b></summary>

```mermaid
flowchart LR
    APP["📱 앱<br/>React + Capacitor"]
    subgraph SRV["RTX 4090 서버 · Docker Compose"]
        H["훈장님 서버 :8000<br/>LangGraph 에이전트<br/>수업 · 이력 · 로그인"]
        AI["AI 서버 :8001<br/>문제생성 · 메모봇 · OCR"]
        V["vLLM :8002<br/>A.X 4.0 Light (W4A16)<br/>LoRA: hunjang · question-gen · josun-eval"]
        OCR["KoHandOCR<br/>손글씨 인식"]
    end
    EXT["바깥 도구<br/>Claude Sonnet(도식 정답지·평가 설명)<br/>바른 맞춤법 · 국어사전 · 위키백과<br/>정책브리핑 뉴스"]
    APP --> H
    APP --> AI
    H --> V
    AI --> V
    AI --> OCR
    H -.-> EXT
    AI -.-> EXT
    classDef ink fill:#F7EEDA,stroke:#2B2420,color:#2B2420
    classDef red fill:#F3D9D3,stroke:#B33A2B,color:#2B2420
    class APP,H,AI,OCR ink
    class V red
```

- 7B 모델 **하나**를 띄우고, 이름만 바꿔 **어댑터 세 개**(훈장님·문제생성·평가)를 골라 부릅니다. GPU 한 장으로 세 모델을 돌리는 방법입니다.
- 배포·되돌리기는 `도구/배포.py`(`make 배포` / `make 롤백`), 설계도는 [`compose/서비스.yml`](compose/서비스.yml)에 있습니다.

</details>

<img src="docs/readme/divider.svg" width="100%" alt=""/>

## 四. 방목(榜目) ― 누가 무엇을 했나

<div align="center">
<img src="docs/readme/team-hopae.svg" width="100%" alt="팀 호패: 현경(훈장님 에이전트·세 스승 수업, 평가 LLM, 앱 뼈대·로그인·손님 모드, vLLM 서빙·MLOps·배포) / 하영(문제생성 LLM 파인튜닝·뉴스 MCP, 메모봇·손글씨 OCR 평가·적용, AI API 서버·앱 연결, LLM 학습 데이터·논제 데이터 구축, 과거길 인트로·서당·이력 화면)"/>
</div>

### 🔴 현경 ― 훈장님과 그 뒤의 모든 것

| 맡은 일 | 한 일 | 자세히 |
|---|---|---|
| **훈장님 에이전트** | LangGraph `agent ⇄ tools` 고리로 만든 수업 에이전트. 평가 JSON을 읽어 진단하고, 항목마다 스승을 정해 수업을 넘기고 다시 받아 옵니다. 도구 13개(진단·스승 호출·도식 정답지·재평가 등). 훈장님 말투·수업을 **LoRA로 학습**하고 골든셋으로 걸러 올렸습니다. | [`hyeonkyeong/hunjang`](hyeonkyeong/hunjang/README.md) · [API](hyeonkyeong/hunjang/API.md) |
| **두 스승의 수업** | 표현 스승: 맞춤법·사전 도구로 가르침. 구성 스승: Claude Sonnet이 학생 글을 **6유형** 도식 정답지로 바꾸면, 그 정답지로 힌트 4단계 퍼즐 수업을 합니다. | [`구성스승_도식수업.ipynb`](hyeonkyeong/구성스승_도식수업.ipynb) |
| **평가 LLM** | 교사 점수를 A.X 4.0 Light에 직접 배운 채점 모델(`josun-eval`). 처음 보는 논제에서 문법 뺀 9개 항목의 교사 일치도(QWK) 평균 **0.413**. 문법은 맞춤법 API 규칙, 구조·논제 이탈은 보정 규칙으로 보완합니다. | [`eval_llm`](eval_llm/README.md) · [`direct545`](eval_llm/direct545/README.md) |
| **앱 뼈대** | React + TypeScript + Capacitor 앱 구조, 서버 연결, 휴대폰 목업 모드, 로그인·다른 사람 답안·추천, **손님 모드**(로그인 없이 시작), 서당 결과 종합 등급. | [`app`](app/README.md) |
| **서빙 · MLOps · 배포** | vLLM 하나 + 어댑터 셋 서빙, Docker Compose 배포·롤백, MLflow 실험 기록·모델 레지스트리·승인, 입력 분포 감시(드리프트), 부하·연기 시험. | [`compose`](compose/서비스.yml) · [`도구`](도구) · [`감시`](감시) |
| **공용 도구** | 맞춤법 검사·국어사전 MCP 도구, 문장 분리기. | [`tools`](tools) |

### 🔵 하영 ― 논제를 내고, 글을 읽고, 길을 여는 일

| 맡은 일 | 한 일 | 자세히 |
|---|---|---|
| **데이터 구축** | 조선 과거시험 **책문 72문항**을 모아 현대어로 풀고 유형을 붙여 앱용 JSON으로 만들었습니다(매주 월요일 0시 회차 교체). 논제 생성 학습 데이터 **1,100행**(일반 논제 1,000 + 뉴스 논제 100)을 직접 만들고 검수했습니다. | [`hayoung/data/chaekmun`](hayoung/data/chaekmun/README.md) |
| **문제생성 LLM** | 분야와 말 한마디로 논제 2개를 추천하는 모델. A.X 4.0 Light에 **QLoRA** 학습, NF4 양자화, 파인튜닝 전후 비교 평가까지 직접 했습니다. 학습 뒤 형식 지키기 **0/30 → 30/30**, 요청 분야 판단 **81/81**. 서버에서는 `question-gen` 어댑터로 올라갑니다. | [`hayoung/question_gen`](hayoung/question_gen/README.md) |
| **뉴스 논제 파이프라인 (MCP)** | "요즘 이슈로" 같은 요청을 **판단 → 정책브리핑 뉴스 MCP 검색 → 논제 생성 → 검수 → 출처(제목·부처·날짜·링크) 표시** 순서로 처리합니다. 이전 대화를 기억하는 멀티턴 추천도 됩니다. | [`hayoung/question_gen`](hayoung/question_gen/README.md) |
| **메모봇** | 과거시험 중 **배경지식만** 알려 주는 도우미. 국어사전·위키백과에서 찾은 근거로만 답하고, 글쓰기·입장·대신 써 주기 요청은 거절합니다. 답해야 할 질문을 잘못 거절한 경우 **0/65**. | [`hayoung/memo`](hayoung/memo/README.md) |
| **손글씨 OCR** | A.X VL·EasyOCR·PaddleOCR·KoHandOCR를 비교해 **KoHandOCR**를 골랐습니다. 맞춤법을 멋대로 고쳐 읽던 VLM 대신, 학생이 틀리게 쓴 글자를 **그대로** 옮기는 비율 8/20 → **16/20**, 글자 오류율 1.4%, 한 장 0.4초 안팎. | [`hayoung/ocr`](hayoung/ocr/README.md) |
| **AI API 서버 · 앱 연결** | 문제생성·메모봇·OCR 세 기능을 묶은 FastAPI 서버를 만들고, 앱의 서당·과거시험·사진 제출 화면에 **실제 API로 연결**했습니다. | [`hayoung/server`](hayoung/server/README.md) |
| **과거길 인트로 · 화면 · 소개 영상** | 유생이 옛 지도 위를 걸어 장원급제하는 **인트로 애니메이션**(맨 위 그림). 서당 탭·논제 채팅, 사진 제출, 메모봇 화면, 답안 이력(원래 글·고친 글 비교), 과거시험 마감·임시저장, 세 스승 그림과 이름, 마패. **30초 서비스 소개 영상** 기획·제작(맨 위 링크). | [`hayoung/intro`](hayoung/intro/README.md) |

<img src="docs/readme/divider.svg" width="100%" alt=""/>

## 五. 문방사우 ― 쓴 도구

| | |
|---|---|
| 🖌️ **앱** | React 19 · TypeScript · Vite · Capacitor(안드로이드) |
| 📜 **모델** | SKT A.X 4.0 Light(7B) + LoRA 세 개 · 서버에서는 4비트(W4A16) |
| 🪵 **서버** | FastAPI · LangGraph · vLLM · KoHandOCR(PaddleOCR) · SQLite |
| 🔖 **바깥 도구** | Claude Sonnet · 바른 맞춤법 API · 국어사전 · 위키백과 · 정책브리핑 뉴스 |
| 🏮 **MLOps** | MLflow(실험·레지스트리) · Docker Compose · 골든셋 게이트 · 드리프트 감시 |

## 六. 고을 지도 ― 폴더

```
josunEssayContest/
├─ app/                 📱 앱 (React + Capacitor)
├─ hyeonkyeong/
│  ├─ hunjang/          🧓 훈장님 에이전트 · 서버 · 스승 수업 · MLOps
│  └─ 구성스승_도식수업.ipynb
├─ eval_llm/            ⚖️ 평가 LLM (어댑터 · 채점 파이프라인 · direct545)
├─ hayoung/
│  ├─ question_gen/     📝 문제생성 LLM
│  ├─ memo/             💬 메모봇
│  ├─ ocr/              📷 손글씨 OCR
│  ├─ server/           🔌 AI API 서버 (문제생성 · 메모봇 · OCR)
│  ├─ data/chaekmun/    📚 책문 72문항
│  └─ intro/            🎬 과거길 인트로
├─ compose/ docker/     🐳 배포 설계도 · 이미지
├─ 도구/ 감시/          🛠️ 배포 · 실험 · 승인 · 드리프트 감시
└─ tools/               🔧 맞춤법 · 국어사전 · 문장 분리
```

## 七. 입문 ― 직접 돌려 보기

GPU·키 없이 **목업**으로 흐름 전체를 볼 수 있습니다.

```bash
# 1) 훈장님 서버 (목업 모델)
cd hyeonkyeong/hunjang
pip install -r requirements.txt
HUNJANG_BACKEND=mock python -m uvicorn api.app:app --port 8000   # PowerShell: $env:HUNJANG_BACKEND="mock"

# 2) 앱 (브라우저)
cd app
npm install
npm run dev        # http://localhost:5173 → 설정에서 '휴대폰 목업' 또는 '훈장님 서버' 선택
```

안드로이드 APK, 실제 모델 서빙, 배포 방법은 [`app/README.md`](app/README.md), [`hyeonkyeong/hunjang/README.md`](hyeonkyeong/hunjang/README.md), [`hayoung/server/README.md`](hayoung/server/README.md)에 있습니다.

<img src="docs/readme/divider.svg" width="100%" alt=""/>

<div align="center">
<sub>
🌸 그림은 모두 이 저장소의 <code>docs/readme/</code> SVG이며, 기기에서 '동작 줄이기'를 켜면 멈춰 보입니다.<br/>
<b>조선논술대전</b> · 현경 · 하영
</sub>
</div>
