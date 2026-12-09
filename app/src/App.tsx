import { HashRouter, Route, Routes } from 'react-router-dom';
import Gwageo from './screens/Gwageo';
import Write from './screens/Write';
import Evaluating from './screens/Evaluating';
import Result, { Detail, Rank } from './screens/Result';
import Seodang from './screens/Seodang';
import Ocr from './screens/Ocr';
import Hunjang from './screens/Hunjang';
import { AnswerView, History, Others, Revise, Settings } from './screens/Misc';

export default function App() {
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
        <Route path="/answer/:id" element={<AnswerView />} />
        <Route path="/others" element={<Others />} />
        <Route path="/settings" element={<Settings />} />
        <Route path="*" element={<Gwageo />} />
      </Routes>
    </HashRouter>
  );
}
