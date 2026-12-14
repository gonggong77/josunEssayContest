// 내 글 가져오기(OCR): 촬영/앨범 → 글자 읽기 → 인식 결과 확인(자신 없는 글자 표시·논제) → 바로 평가(글쓰기 화면은 건너뜀)
import { useEffect, useRef, useState } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { runOcr } from '../api/services';
import { getConfig } from '../api/config';
import type { Topic } from '../api/types';
import Wongoji, { wongojiCount } from '../components/Wongoji';
import { Screen } from '../components/ui';
import SeodangSteps from '../components/SeodangSteps';
import { setDraft } from '../store';
import { photoHandoff } from '../photoHandoff';

export default function Ocr() {
  const nav = useNavigate();
  const loc = useLocation();
  const st = (loc.state ?? {}) as { topic: Topic | null; categoryName?: string; source?: string };
  const steps = st.source === 'gwageo' ? undefined : <SeodangSteps step={2} />; // 서당에서 온 경우만 진행 단계 표시
  const [stage, setStage] = useState<'shoot' | 'reading' | 'check'>(photoHandoff.file ? 'reading' : 'shoot');
  const [img, setImg] = useState<string | null>(null);
  const [text, setText] = useState('');
  const [unc, setUnc] = useState<number[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [topicText, setTopicText] = useState(st.topic?.text ?? '');
  const fileCam = useRef<HTMLInputElement>(null);
  const fileAlbum = useRef<HTMLInputElement>(null);

  const onFile = async (f?: File) => {
    if (!f) return;
    setImg(URL.createObjectURL(f));
    setStage('reading');
    setErr(null);
    try {
      const r = await runOcr(f, st.topic?.text);
      setText(r.text);
      setUnc(r.uncertain);
      setStage('check');
    } catch (e) {
      setErr((e as Error).message); // 예: 종이 전체가 잘 보이게 다시 찍어 주세요
      setStage('shoot');
    }
  };
  // 서당 '+'에서 사진을 골라 왔으면 바로 글자를 읽는다
  useEffect(() => { const f = photoHandoff.file; photoHandoff.file = null; if (f) onFile(f); }, []); // eslint-disable-line
  const submit = () => {
    const topic: Topic = st.topic ?? { id: `ocr-${Date.now()}`, text: topicText, length: Number(topicText.match(/(\d{3,4})자/)?.[1] ?? 800) };
    setDraft({ source: 'seodang', topic, text, inputMethod: 'ocr', uncertain: unc, categoryName: st.categoryName });
    nav('/evaluating', { replace: true }); // 원고지·메모봇 글쓰기 화면을 거치지 않고 바로 평가
  };

  if (stage === 'check') {
    return (
      <Screen back onBack={() => setStage('shoot')} title={steps ? '서당' : '인식 결과 확인'} sun={false} sub={steps}
        bottom={<button className="btn dark" disabled={!topicText.trim()} onClick={submit}>제출하고 평가받기</button>}>
        <div className="card row" style={{ alignItems: 'center', padding: 10 }}>
          {img && <img src={img} style={{ width: 44, height: 44, objectFit: 'cover', borderRadius: 8, flex: 'none' }} />}
          <div><b className="small">원고지 1장 · {wongojiCount(text)}자 인식</b>{getConfig().mode !== 'server' && <div className="small muted">OCR 목업 결과 · 실제 OCR 모델 연결 시 사진 내용으로 바뀜</div>}</div>
          <button className="chip" style={{ flex: 'none' }} onClick={() => setStage('shoot')}>다시 찍기</button>
        </div>
        <div className="notice" style={{ margin: '10px 0' }}>빨갛게 표시된 글자는 읽기가 자신 없는 곳이에요. 읽기가 틀린 글자만 고치세요. 평가는 원래 답안 그대로 해요.</div>
        <div className="card" style={{ marginBottom: 10 }}>
          <div style={{ fontSize: 15, fontWeight: 700 }}>이 글의 논제</div>
          {st.topic
            ? <div className="serif" style={{ marginTop: 4, whiteSpace: 'pre-line' }}>{st.topic.text}</div>
            : <textarea value={topicText} onChange={e => setTopicText(e.target.value)} placeholder="이 글의 논제를 적어 주세요" aria-label="이 글의 논제" rows={3} style={{ width: '100%', border: '1px solid var(--line)', borderRadius: 10, padding: 8, background: '#fffdf8', marginTop: 4 }} />}
        </div>
        <Wongoji value={text} onChange={v => { setText(v); }} uncertain={unc} minRows={10} />
      </Screen>
    );
  }
  return (
    <Screen back title={steps ? '서당' : '내 글 가져오기'} sun={false} sub={steps}
      bottom={stage === 'reading' ? <button className="btn light" onClick={() => setStage('shoot')}>취소하고 다시 찍기</button> : (
        <div style={{ display: 'flex', justifyContent: 'space-around', alignItems: 'center' }}>
          <button className="camera" onClick={() => fileAlbum.current?.click()} aria-label="앨범">🖼</button>
          <button onClick={() => fileCam.current?.click()} aria-label="촬영" style={{ width: 70, height: 70, borderRadius: '50%', border: '4px solid #2a2522', background: 'var(--red)', boxShadow: 'inset 0 0 0 4px #fff' }} />
          <span style={{ width: 42 }} />{/* 빨간 버튼을 가운데에 두기 위한 빈칸 */}
        </div>
      )}>
      <div style={{ background: '#221e1c', borderRadius: 18, padding: 14, position: 'relative' }}>
        <div style={{ aspectRatio: '3/4', borderRadius: 6, background: img ? `center/cover url(${img})` : 'repeating-linear-gradient(0deg,#f3ddd5 0 1px,transparent 1px 18px),repeating-linear-gradient(90deg,#f3ddd5 0 1px,#fbf7f2 1px 18px)', position: 'relative', overflow: 'hidden' }}>
          {stage === 'reading' && <div style={{ position: 'absolute', left: 0, right: 0, height: 3, background: 'var(--red)', animation: 'scan 1.4s linear infinite', boxShadow: '0 0 12px var(--red)' }} />}
          <div style={{ position: 'absolute', left: '50%', bottom: 10, transform: 'translateX(-50%)', background: '#fffdf8', borderRadius: 999, padding: '4px 10px', fontSize: 11, whiteSpace: 'nowrap' }}>원고지가 화면 안에 꽉 차게 맞춰 주세요</div>
        </div>
        {[[8, 8, 'Top', 'Left'], [8, 8, 'Top', 'Right'], [8, 8, 'Bottom', 'Left'], [8, 8, 'Bottom', 'Right']].map(([, , v, h]) => (
          <span key={`${v}${h}`} style={{ position: 'absolute', [String(v).toLowerCase()]: 8, [String(h).toLowerCase()]: 8, width: 22, height: 22, [`border${v}`]: '3px solid var(--red)', [`border${h}`]: '3px solid var(--red)' }} />
        ))}
      </div>
      {err && stage === 'shoot' && (
        <div className="notice" style={{ marginTop: 14 }}>
          {err}
          <div><button className="chip" style={{ marginTop: 8 }} onClick={() => { setErr(null); fileCam.current?.click(); }}>다시 찍기</button></div>
        </div>
      )}
      {stage === 'reading' && (
        <div className="card" style={{ marginTop: 14 }}>
          <b>글자를 읽는 중이에요</b>
          <div className="row small" style={{ marginTop: 6 }}><span className="stepline done">사진 보정</span><span className="stepline now">글자 인식</span><span className="stepline todo">원고지 칸에 맞추기</span></div>
        </div>
      )}
      <input ref={fileCam} type="file" accept="image/*" capture="environment" hidden onChange={e => onFile(e.target.files?.[0])} />
      <input ref={fileAlbum} type="file" accept="image/*" hidden onChange={e => onFile(e.target.files?.[0])} />
      <style>{'@keyframes scan { from { top: 0 } to { top: 100% } }'}</style>
    </Screen>
  );
}
