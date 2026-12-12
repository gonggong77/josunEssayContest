import { useState } from 'react';
import { HashRouter, Route, Routes } from 'react-router-dom';
import IntroGwageo from './components/intro/IntroGwageo';
import Gwageo from './screens/Gwageo';
import Write from './screens/Write';
import Evaluating from './screens/Evaluating';
import Result, { Detail, Rank } from './screens/Result';
import Seodang from './screens/Seodang';
import Ocr from './screens/Ocr';
import Hunjang from './screens/Hunjang';
import { AnswerView, History, Others, Revise, SeodangCompare, Settings } from './screens/Misc';

export default function App() {
  // 앱을 열 때마다 인트로를 먼저 보여 주고, SKIP·시작하기를 누르면 메인 화면으로 간다
  const [intro, setIntro] = useState(true);
  const finishIntro = () => {
    // 인트로용 글꼴(한자 몇 자만 든 Noto Serif KR)이 남으면 앱 글꼴이 바탕체로 바뀌므로 지운다
    document.querySelectorAll('link[data-ig-font]').forEach(l => l.remove());
    window.location.hash = '/';
    setIntro(false);
  };
  if (intro) return <IntroGwageo onFinish={finishIntro} />;
  return (
    <HashRouter>
      <Routes>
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
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Gwageo />} />
      </Routes>
    </HashRouter>
  );
}
