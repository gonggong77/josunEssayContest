import { useState } from 'react';
import { afterIntroHash } from './introReturn';
import { HashRouter, Navigate, Outlet, Route, Routes } from 'react-router-dom';
import IntroGwageo from './components/intro/IntroGwageo';
import Gwageo from './screens/Gwageo';
import Write from './screens/Write';
import Evaluating from './screens/Evaluating';
import Result, { Detail, Rank } from './screens/Result';
import Seodang from './screens/Seodang';
import Ocr from './screens/Ocr';
import Hunjang from './screens/Hunjang';
import { AnswerView, History, OtherAnswerView, Others, Revise, SeodangCompare, Settings } from './screens/Misc';
import Login from './screens/Login';
import { needLogin } from './api/auth';

// 서버 모드에서 로그인 안 했으면 로그인 화면으로(설정은 서버 주소·모드를 바꿀 수 있게 열어 둔다)
const RequireLogin = () => (needLogin() ? <Navigate to="/login" replace /> : <Outlet />);

export default function App() {
  // 앱을 열 때마다 인트로를 먼저 보여 주고, SKIP·시작하기를 누르면 메인 화면으로 간다
  const [intro, setIntro] = useState(true);
  // 새로고침 전에 보던 주소(예: #/settings)를 기억해 두었다가 인트로가 끝나면 그리로 돌아간다(U2)
  const [back] = useState(() => afterIntroHash(window.location.hash));
  const finishIntro = () => {
    // 인트로용 글꼴(한자 몇 자만 든 Noto Serif KR)이 남으면 앱 글꼴이 바탕체로 바뀌므로 지운다
    document.querySelectorAll('link[data-ig-font]').forEach(l => l.remove());
    window.location.hash = back;
    setIntro(false);
  };
  if (intro) return <IntroGwageo onFinish={finishIntro} />;
  return (
    <HashRouter>
      <Routes>
        <Route path="/login" element={<Login />} />
        <Route path="/settings" element={<Settings />} />
        <Route element={<RequireLogin />}>
        <Route path="/" element={<Gwageo />} />
        <Route path="/write" element={<Write />} />
        <Route path="/evaluating" element={<Evaluating />} />
        <Route path="/result/:id" element={<Result />} />
        <Route path="/result/:id/detail" element={<Detail />} />
        <Route path="/result/:id/rank" element={<Rank />} />
        <Route path="/seodang" element={<Seodang />} />
        <Route path="/ocr" element={<Ocr />} />
        <Route path="/hunjang/:sid" element={<Hunjang />} />
        <Route path="/revise/:sid" element={<Revise />} />
        <Route path="/history" element={<History />} />
        <Route path="/history/seodang/:rootId" element={<SeodangCompare />} />
        <Route path="/answer/:id" element={<AnswerView />} />
        <Route path="/others" element={<Others />} />
        <Route path="/others/:id" element={<OtherAnswerView />} />
        <Route path="*" element={<Gwageo />} />
        </Route>
      </Routes>
    </HashRouter>
  );
}
