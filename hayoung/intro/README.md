# 과거길 인트로 애니메이션

앱에 처음 들어올 때 나오는 약 7초짜리 인트로입니다. 갓 쓴 유생이 옛 지도 위 길을 걸어 고을 네 곳(서당 입문 → 원고지에 쓰기 → 채점 → 훈장님 수업)을 지나고, 끝에서 장원급제합니다.

아직 앱(`app/`)에는 붙이지 않았습니다. 이 폴더에만 올려 두었고, 붙이는 방법은 아래에 적었습니다.

## 파일

| 파일 | 내용 |
|---|---|
| `intro_gwageo.html` | 원본 시안. 브라우저로 바로 열어 볼 수 있음(휴대폰 테두리·"처음부터 다시 재생" 줄 포함) |
| `IntroGwageo.tsx` | 같은 내용을 옮긴 React(TypeScript) 컴포넌트 |
| `IntroGwageo.css` | 컴포넌트 스타일 |

## 컴포넌트가 원본과 다른 점

- 휴대폰 테두리와 "처음부터 다시 재생" 줄을 뺐고, 화면 전체를 채웁니다(`position: fixed; inset: 0; z-index: 1000`).
- **SKIP**이나 **시작하기**를 누르면 `onFinish()`를 부릅니다. 원본의 "여기서 서비스 첫 화면이 열려요" 안내 화면은 뺐습니다.
- 끝 화면의 "한 번 더 보기"는 그대로 두었습니다(애니메이션을 처음부터 다시 재생).
- 앱 전역 CSS와 겹치지 않게 클래스 이름은 `ig-`로 시작하고, SVG id는 `useId`로 만듭니다.
- 글꼴(Gowun Batang, Gowun Dodum, Noto Serif KR 일부)은 컴포넌트가 Google Fonts `<link>`를 `<head>`에 한 번 넣습니다. 인터넷이 없으면 1.5초 뒤 시스템 글꼴로 시작합니다.
- 기기에서 "동작 줄이기"를 켜 두면 원본처럼 바로 장원급제 화면을 보여 줍니다.
- 새 패키지는 쓰지 않았습니다(react만 씀).

## 앱에 붙이는 방법

### 1. 파일 복사

```
hayoung/intro/IntroGwageo.tsx  →  app/src/components/intro/IntroGwageo.tsx
hayoung/intro/IntroGwageo.css  →  app/src/components/intro/IntroGwageo.css
```

### 2. `app/src/App.tsx`에서 처음 방문 때만 보여 주기

`localStorage`의 `intro_seen` 값으로 한 번 본 사람에게는 다시 보여 주지 않습니다. 주소에 `?intro=1`을 붙이면 본 적이 있어도 다시 나옵니다.

```tsx
import { useState } from 'react';
import { HashRouter, Route, Routes } from 'react-router-dom';
import IntroGwageo from './components/intro/IntroGwageo';
// ... 기존 화면 import는 그대로

const INTRO_KEY = 'intro_seen';

function shouldShowIntro(): boolean {
  // ?intro=1 이면 무조건 다시 보기 (HashRouter라 # 앞의 ?를 봄)
  if (new URLSearchParams(window.location.search).get('intro') === '1') return true;
  try {
    return localStorage.getItem(INTRO_KEY) !== '1';
  } catch {
    return false; // 저장소를 못 쓰는 환경이면 인트로를 건너뜀
  }
}

export default function App() {
  const [showIntro, setShowIntro] = useState(shouldShowIntro);

  const finishIntro = () => {
    try {
      localStorage.setItem(INTRO_KEY, '1');
    } catch {
      /* 저장 못 해도 이번에는 닫음 */
    }
    setShowIntro(false);
  };

  if (showIntro) return <IntroGwageo onFinish={finishIntro} />;

  return (
    <HashRouter>
      <Routes>
        {/* 기존 Route 그대로 */}
      </Routes>
    </HashRouter>
  );
}
```

### 3. 다시 보기

- 브라우저: `http://localhost:5173/?intro=1` (해시 주소 앞에 붙임. 예: `/?intro=1#/write`)
- 처음 방문 상태로 되돌리기: 개발자 도구 콘솔에서 `localStorage.removeItem('intro_seen')` 후 새로고침

## 확인한 것

저장소 밖 임시 폴더에 앱 `src`를 복사하고 위 방법대로 붙여서 검사했습니다(저장소의 `app/`은 건드리지 않음).

- `tsc -b`(앱 tsconfig 그대로, TypeScript 7.0.2): 통과
- `tsc --strict --noEmit`: 통과
- `vite build`: 통과
- `oxlint`: 경고 없음
- 헤드리스 크롬으로 `?intro=1` 화면 캡처: 걷는 중, 둘째 고을 도착, 장원급제 끝 화면이 원본과 같게 나옴

버튼을 눌러 `onFinish()`가 불리는지는 직접 눌러 보지 않았습니다(코드상 SKIP·시작하기 버튼의 `onClick`에 바로 연결).
