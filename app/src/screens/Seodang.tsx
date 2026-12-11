// 서당: 카테고리 4개 탭 + 문제생성 LLM(논제 도우미)과 채팅 + 추천 칩 2개 → 논제 추천 2개 → 답안 작성/사진
// 훈장님은 여기서 나오지 않는다(평가 JSON이 나온 뒤 처음 등장).
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CATEGORIES, CHIPS, type CategoryId } from '../data/sample';
import { recommendTopics, type NewsSource } from '../api/services';
import { getConfig } from '../api/config';
import type { Topic } from '../api/types';
import { Screen, Sheet, scrollToEnd } from '../components/ui';
import { getDraft, setDraft, type Draft } from '../store';
import { photoHandoff } from '../photoHandoff';

interface Msg { me?: boolean; text: string; topics?: Topic[]; memory?: string; news?: boolean; sources?: NewsSource[] }
const BOT = '논제 도우미';
const history: Record<string, Msg[]> = {}; // 카테고리별 대화(앱 켜져 있는 동안)
const rounds: Record<string, number> = {};
const asked: Partial<Record<CategoryId, boolean>> = {}; // 첫 요청을 보낸 카테고리(그 뒤에는 추천 칩 2개를 숨김)
const drafts: Record<string, Draft> = {}; // 논제별로 쓰다 만 글(앱 켜져 있는 동안). 논제 글이 이름표
const keepDraft = () => { const d = getDraft(); if (d?.source === 'seodang' && d.text.trim()) drafts[d.topic.text] = d; };

export default function Seodang() {
  const nav = useNavigate();
  const [cat, setCat] = useState<CategoryId>('free');
  const [msgs, setMsgs] = useState<Msg[]>(history[cat] ?? []);
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState<CategoryId | null>(null); // 답을 기다리는 카테고리
  const [plus, setPlus] = useState(false); // '+' 메뉴(카메라·앨범)
  const fileCam = useRef<HTMLInputElement>(null);
  const fileAlbum = useRef<HTMLInputElement>(null);
  const end = useRef<HTMLDivElement>(null);
  const shown = useRef(cat); // 지금 보고 있는 카테고리(답이 늦게 와도 최신 값을 알기 위해)
  useEffect(() => { shown.current = cat; setMsgs(history[cat] ?? []); }, [cat]);
  useEffect(() => { scrollToEnd(end.current); }, [msgs, cat]);
  useEffect(keepDraft, []); // 글쓰기에서 나왔을 때 쓰던 글을 챙겨 둔다
  // 카테고리 c의 대화를 바꾸고, 지금 보고 있는 탭이면 화면에도 반영
  const put = (c: CategoryId, list: Msg[]) => { history[c] = list; if (shown.current === c) setMsgs(list); };
  const catName = CATEGORIES.find(c => c.id === cat)!.name;

  const ask = async (text: string) => {
    if (!text.trim() || busy) return;
    asked[cat] = true;
    setQ('');
    put(cat, [...(history[cat] ?? []), { me: true, text }]);
    setBusy(cat);
    const r = rounds[cat] ?? 0;
    rounds[cat] = r + 1;
    try {
      const res = await recommendTopics(cat, text, r);
      const bot: Msg = { text: res.text, topics: res.topics, memory: res.memory, news: res.news, sources: res.sources };
      if (res.category && res.category !== cat) {
        // 다른 분야를 요청해 카테고리가 바뀜 → 이 요청과 답을 바뀐 탭으로 옮기고 탭도 이동
        const old = history[cat] ?? [];
        put(cat, old.length && old[old.length - 1].me && old[old.length - 1].text === text ? old.slice(0, -1) : old);
        put(res.category, [...(history[res.category] ?? []), { me: true, text }, bot]);
        asked[res.category] = true;
        if (shown.current === cat) setCat(res.category); // 그 사이 다른 탭으로 옮겼으면 보던 탭에 둠
      } else put(cat, [...(history[cat] ?? []), bot]);
    } catch (e) {
      put(cat, [...(history[cat] ?? []), { text: (e as Error).message }]);
    } finally { setBusy(null); }
  };
  const write = (t: Topic) => {
    keepDraft();
    const saved = drafts[t.text]; // 같은 논제를 다시 누르면 이어 쓰기
    delete drafts[t.text]; // 글쓰기로 옮겼으니 지운다(제출한 글이 되살아나지 않게)
    setDraft(saved ?? { source: 'seodang', topic: t, text: '', inputMethod: 'typed', categoryName: catName });
    nav('/write');
  };
  // 고른 사진을 카메라 화면에 넘겨 바로 글자를 읽게 한다
  const onPhoto = (f?: File) => {
    if (!f) return;
    photoHandoff.file = f;
    nav('/ocr', { state: { topic: null, categoryName: catName } });
  };

  // 추천 칩 2개: 이 카테고리에서 아직 요청을 보내지 않았을 때만
  const suggestChips = !asked[cat] && CHIPS[cat].map(c => <button key={c} className="chip" onClick={() => ask(c)}>{c}</button>);

  return (
    <Screen back onBack={() => nav('/')} title="서당" sun={false}
      right={<button className="pillbtn" onClick={() => nav('/history', { state: { pick: true } })}>내 답안 수업</button>}
      bottom={<div className="row" style={{ alignItems: 'center' }}>
        <button className="camera" style={{ flex: 'none', fontSize: 26, lineHeight: 1 }} aria-label="사진으로 내 글 가져오기" onClick={() => setPlus(true)}>+</button>
        <div className="inputbar"><input value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && ask(q)} placeholder="원하는 논제를 요청해 보세요" /><button className="send" disabled={!q.trim() || !!busy} onClick={() => ask(q)}>↑</button></div>
      </div>}>
      <div className="tabs">{CATEGORIES.map(c => <button key={c.id} className={`chip ${c.id === cat ? 'on' : ''}`} onClick={() => setCat(c.id)}>{c.name}</button>)}</div>
      <div className="chat">
        <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div>서당에 온 걸 환영해요. {catName} 논제를 받아 글을 써도 좋고, 카메라로 원고지에 쓴 글을 찍어 가져와도 좋아요. 글을 내면 훈장님이 평가를 보고 수업해 주십니다.</div>
        {msgs.length === 0 && <div className="chips">{suggestChips}</div>}
        {msgs.map((m, i) => m.me ? <div key={i} className="bubble me">{m.text}</div> : (
          <div key={i} style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            {m.memory && <span className="tag" style={{ alignSelf: 'flex-start' }}>기억해요 · {m.memory}</span>}
            <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div>{m.text}</div>
            {m.topics?.map((t, k) => (
              <button key={t.id} className="card" style={{ textAlign: 'left', padding: '10px 12px', display: 'flex', gap: 10, fontSize: 13 }} onClick={() => write(t)}>
                <span className="tag" style={{ flex: 'none', alignSelf: 'flex-start' }}>{k + 1}</span><span className="serif">{t.text}</span>
              </button>
            ))}
            {m.sources && m.sources.length > 0 ? (
              <div className="muted" style={{ fontSize: 11, padding: '0 4px' }}>
                <div>📰 참고한 뉴스</div>
                {m.sources.map(s => <div key={s.url}><a href={s.url} target="_blank" rel="noreferrer" style={{ color: 'inherit', textDecoration: 'underline' }}>{s.title}</a> · {s.press} · <span style={{ whiteSpace: 'nowrap' }}>{s.date}</span></div>)}
              </div>
            ) : m.news && getConfig().mode !== 'server' && <span className="tag gray" style={{ alignSelf: 'flex-start' }}>✓ 뉴스 검색 완료 · 목업</span>}
            {i === msgs.length - 1 && <div className="chips">{suggestChips}<button className="chip" onClick={() => ask('다시 추천해 줘')}>↻ 다시 추천</button></div>}
          </div>
        ))}
        {busy === cat && <div className="bubble them"><div className="who"><span className="tag gray">{BOT}</span></div><span className="typing"><i /><i /><i /></span></div>}
        <div ref={end} />
      </div>
      {plus && (
        <Sheet onClose={() => setPlus(false)}>
          <div className="list">
            <button className="btn light" onClick={() => { setPlus(false); fileCam.current?.click(); }}>📷 카메라로 찍기</button>
            <button className="btn light" onClick={() => { setPlus(false); fileAlbum.current?.click(); }}>🖼 앨범에서 고르기</button>
          </div>
        </Sheet>
      )}
      <input ref={fileCam} type="file" accept="image/*" capture="environment" hidden onChange={e => onPhoto(e.target.files?.[0])} />
      <input ref={fileAlbum} type="file" accept="image/*" hidden onChange={e => onPhoto(e.target.files?.[0])} />
    </Screen>
  );
}
