// 서당: 카테고리 5개 탭 + 문제생성 LLM(논제 도우미)과 채팅 + 추천 칩 2개 → 논제 추천 5개 → 답안 작성/사진
// 훈장님은 여기서 나오지 않는다(평가 JSON이 나온 뒤 처음 등장).
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CATEGORIES, CHIPS, type CategoryId } from '../data/sample';
import { recommendTopics } from '../api/services';
import type { Topic } from '../api/types';
import { Screen, scrollToEnd } from '../components/ui';
import { setDraft } from '../store';

interface Msg { me?: boolean; text: string; topics?: Topic[]; memory?: string; news?: boolean }
const BOT = '논제 도우미';
const history: Record<string, Msg[]> = {}; // 카테고리별 대화(앱 켜져 있는 동안)
const rounds: Record<string, number> = {};

export default function Seodang() {
  const nav = useNavigate();
  const [cat, setCat] = useState<CategoryId>('free');
  const [msgs, setMsgs] = useState<Msg[]>(history[cat] ?? []);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [picked, setPicked] = useState<Topic | null>(null);
  const end = useRef<HTMLDivElement>(null);
  useEffect(() => { setMsgs(history[cat] ?? []); setPicked(null); }, [cat]);
  useEffect(() => { history[cat] = msgs; scrollToEnd(end.current); }, [msgs, cat]);
  const catName = CATEGORIES.find(c => c.id === cat)!.name;

  const ask = async (text: string) => {
    if (!text.trim() || busy) return;
    setQ('');
    setPicked(null);
    setMsgs(m => [...m, { me: true, text }]);
    setBusy(true);
    const r = rounds[cat] ?? 0;
    rounds[cat] = r + 1;
    const res = await recommendTopics(cat, text, r);
    const mem = res.text.match(/\(기억해 둔 선호: (.*)\)/)?.[1];
    setMsgs(m => [...m, { text: res.text.replace(/\s*\(기억해 둔 선호.*\)/, ''), topics: res.topics, memory: mem, news: res.text.startsWith('최신') }]);
    setBusy(false);
  };
  const write = (t: Topic) => { setDraft({ source: 'seodang', topic: t, text: '', inputMethod: 'typed', categoryName: catName }); nav('/write'); };
  const photo = (t?: Topic) => nav('/ocr', { state: { topic: t ?? null, categoryName: catName } });

  if (picked) {
    return (
      <Screen back onBack={() => setPicked(null)} title="서당"
        bottom={<>
          <button className="btn light" onClick={() => { setPicked(null); ask('다른 논제도 추천해 줘'); }}>다른 논제 받기</button>
          <div className="row"><button className="btn light" onClick={() => photo(picked)}>📷 사진으로 내기</button><button className="btn dark" onClick={() => write(picked)}>이 논제로 답안 쓰기</button></div>
        </>}>
        <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div>좋은 논제를 골랐어요. 이 논제로 글을 써 보세요.</div>
        <div className="card" style={{ marginTop: 14, padding: 20 }}>
          <div className="small" style={{ color: 'var(--red)' }}>{catName} · 추천 논제</div>
          <div className="serif" style={{ fontSize: 20, fontWeight: 700, margin: '6px 0', lineHeight: 1.5 }}>{picked.text}</div>
          <div className="small muted">권장 분량 {picked.length ?? 800}자 · 원고지에 직접 쓰거나 손으로 쓴 원고지를 찍어 낼 수 있어요</div>
        </div>
      </Screen>
    );
  }

  return (
    <Screen back onBack={() => nav('/')} title="서당" sun={false}
      right={<button className="pillbtn" onClick={() => nav('/history', { state: { pick: true } })}>내 답안 수업</button>}
      bottom={<div className="row" style={{ alignItems: 'center' }}>
        <button className="camera" style={{ flex: 'none' }} aria-label="사진으로 내 글 가져오기" onClick={() => photo()}>📷</button>
        <div className="inputbar"><input value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && ask(q)} placeholder="원하는 논제를 요청해 보세요" /><button className="send" disabled={!q.trim() || busy} onClick={() => ask(q)}>↑</button></div>
      </div>}>
      <div className="tabs">{CATEGORIES.map(c => <button key={c.id} className={`chip ${c.id === cat ? 'on' : ''}`} onClick={() => setCat(c.id)}>{c.name}</button>)}</div>
      <div className="chat">
        <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div>서당에 온 걸 환영해요. {catName} 논제를 받아 글을 써도 좋고, 카메라로 원고지에 쓴 글을 찍어 가져와도 좋아요. 글을 내면 훈장님이 평가를 보고 수업해 주십니다.</div>
        {msgs.length === 0 && <div className="chips">{CHIPS[cat].map(c => <button key={c} className="chip" onClick={() => ask(c)}>{c}</button>)}</div>}
        {msgs.map((m, i) => m.me ? <div key={i} className="bubble me">{m.text}</div> : (
          <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {m.memory && <span className="tag" style={{ alignSelf: 'flex-start' }}>기억해요 · {m.memory}</span>}
            <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div>{m.text}</div>
            {m.news && <span className="tag gray" style={{ alignSelf: 'flex-start' }}>✓ 뉴스 검색 완료 · 목업</span>}
            {m.topics?.map((t, k) => (
              <button key={t.id} className="card" style={{ textAlign: 'left', padding: '10px 12px', display: 'flex', gap: 10, fontSize: 13 }} onClick={() => setPicked(t)}>
                <span className="tag" style={{ flex: 'none', alignSelf: 'flex-start' }}>{k + 1}</span><span className="serif">{t.text}</span>
              </button>
            ))}
            {i === msgs.length - 1 && <div className="chips">{CHIPS[cat].map(c => <button key={c} className="chip" onClick={() => ask(c)}>{c}</button>)}<button className="chip" onClick={() => ask('다시 추천해 줘')}>↻ 다시 추천</button></div>}
          </div>
        ))}
        {busy && <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div><span className="typing"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>
    </Screen>
  );
}
