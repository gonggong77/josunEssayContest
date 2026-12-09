// 훈장님 수업 화면. 훈장님·표현 스승·구성 스승(이이 선생)·원고지 스승이 각자 말하는 것처럼 보이게 그린다.
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/backend';
import type { ActionResponse, ChatMessage, Score, Speaker, TurnResponse } from '../api/types';
import DiagramBoard from '../components/DiagramBoard';
import { AREA_COLOR, Dialog, ErrorBox, Loading, Portal, Screen, scrollToEnd } from '../components/ui';
import { handoff } from '../store';

export const PERSONA: Record<Exclude<Speaker, 'student'>, { name: string; ch: string; sub: string; quote: string; items: string[] }> = {
  hunjang: { name: '훈장님', ch: '訓', sub: '서당 훈장', quote: '', items: [] },
  expression: { name: '표현 스승', ch: '表', sub: '표현 스승 · 낱말과 맞춤법', quote: '바른 말과 알맞은 낱말이 글의 옷이오.', items: ['문법', '단어'] },
  structure: { name: '이이 선생', ch: '珥', sub: '구성 스승 · 율곡 이이', quote: '처음 뵙겠소. 글은 뼈대가 서야 바로 서는 법이오. 그대의 논증을 도형으로 옮겨 함께 살펴봅시다.', items: ['문단 내 구조', '글 구조'] },
  manuscript: { name: '원고지 스승', ch: '稿', sub: '원고지 스승 · 원고지 쓰는 법', quote: '칸에 맞춰 바르게 쓰는 것이 시작이오.', items: ['원고지'] },
};

function ScoreCard({ scores, onMore }: { scores: Score[]; onMore: () => void }) {
  const areas = (['표현', '구성', '내용'] as const).map(a => {
    const xs = scores.filter(s => s.area === a).map(s => s.score);
    return { a, avg: xs.reduce((s, x) => s + x, 0) / Math.max(1, xs.length) };
  });
  const min = Math.min(...areas.map(x => x.avg));
  const weak = scores.filter(s => s.score <= 1);
  return (
    <div className="card" style={{ padding: 14 }}>
      <div className="small" style={{ color: 'var(--red)', fontWeight: 700, marginBottom: 6 }}>평가 요약</div>
      {areas.map(x => (
        <div key={x.a} style={{ display: 'grid', gridTemplateColumns: '36px 1fr 30px', alignItems: 'center', gap: 8, fontSize: 13 }}>
          <b style={{ color: x.avg === min ? 'var(--red)' : undefined }}>{x.a}</b>
          <div className="bar grow"><i style={{ width: `${(x.avg / 3) * 100}%`, background: x.avg === min ? 'var(--red)' : AREA_COLOR[x.a] }} /></div>
          <b style={{ textAlign: 'right' }}>{x.avg.toFixed(1)}</b>
        </div>
      ))}
      {weak.length > 0 && <div className="small muted" style={{ marginTop: 6 }}>부족한 항목 · {weak.map(w => `${w.item}(${w.label})`).join(', ')}</div>}
      <button className="chip" style={{ marginTop: 8 }} onClick={onMore}>평가 자세히 보기 ›</button>
    </div>
  );
}

function TeacherCard({ sp }: { sp: Exclude<Speaker, 'student' | 'hunjang'> }) {
  const p = PERSONA[sp];
  return (
    <div className="card" style={{ textAlign: 'center', padding: 18 }}>
      <div className="small" style={{ color: 'var(--red)' }}>새로운 스승이 입장했어요</div>
      <div className={`avatar av-${sp}`} style={{ width: 54, height: 54, fontSize: 24, margin: '10px auto 6px' }}>{p.ch}</div>
      <div className="serif" style={{ fontSize: 20, fontWeight: 700 }}>{p.name}</div>
      <div className="small muted">{p.sub}</div>
      {p.quote && <div className="notice" style={{ margin: '10px 0 6px', background: '#f6e7df', color: 'var(--ink)' }}>“{p.quote}”</div>}
    </div>
  );
}

function Bubble({ m }: { m: ChatMessage }) {
  if (m.speaker === 'student') return <div className="bubble me">{m.text}</div>;
  return (
    <div className={`bubble them sp-${m.speaker}`}>
      <div className="who"><span className={`avatar av-${m.speaker}`} style={{ width: 20, height: 20, fontSize: 10 }}>{PERSONA[m.speaker].ch}</span><span className="tag">{m.speaker_name || PERSONA[m.speaker].name}</span></div>
      {m.text}
    </div>
  );
}

export default function Hunjang() {
  const { sid } = useParams();
  const nav = useNavigate();
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [turn, setTurn] = useState<TurnResponse | null>(null);
  const [firstScores, setFirstScores] = useState<Score[]>([]);
  const [subId, setSubId] = useState<string | undefined>();
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [diagram, setDiagram] = useState(false);
  const [leaveAsk, setLeaveAsk] = useState(false);
  const [shown, setShown] = useState(0); // 화면에 띄운 말풍선 수. 나머지는 하나씩 차례로 띄운다
  const end = useRef<HTMLDivElement>(null);

  const load = async () => {
    if (!sid) return;
    setErr(null);
    try {
      const t = await api().getSession(sid);
      setTurn(t);
      setMsgs(t.messages);
      // 막 시작한 수업만 하나씩 띄운다. 다시 들어오거나 글을 고치고 돌아오면 지난 대화는 바로 다 보여 준다
      const fresh = handoff.turn?.session_id === sid && handoff.turn.messages.length === t.messages.length;
      if (!fresh) setShown(t.messages.length);
      setSubId(t.submission_id);
      setFirstScores(t.scores);
    } catch (e) {
      // 서버가 GET을 아직 못 줄 때를 대비해 방금 받은 첫 턴으로 시작
      if (handoff.turn?.session_id === sid) { setTurn(handoff.turn); setMsgs(handoff.turn.messages); setFirstScores(handoff.turn.scores); }
      else setErr((e as Error).message);
    }
  };
  useEffect(() => { load(); }, [sid]); // eslint-disable-line
  // 다음 말풍선: 학생 말은 바로, 스승 말은 '입력 중' 뒤에 글 길이만큼 기다렸다가. 평가 요약 뒤에는 조금 더 쉰다.
  useEffect(() => {
    if (shown >= msgs.length) return;
    const m = msgs[shown];
    const ms = m.speaker === 'student' ? 0 : Math.min(2200, 600 + m.text.length * 18) + (shown === 1 && firstScores.length ? 1200 : 0);
    const t = setTimeout(() => setShown(n => n + 1), ms);
    return () => clearTimeout(t);
  }, [shown, msgs, firstScores.length]);
  useEffect(() => { scrollToEnd(end.current); }, [shown, busy, turn?.ui.mode]);

  const apply = (t: TurnResponse) => {
    setTurn(t);
    // 서버가 학생 말도 돌려주면 화면에 먼저 붙여 둔 임시 말풍선을 서버 것으로 바꾼다
    const echoes = t.messages.some(x => x.speaker === 'student');
    setMsgs(m => [...(echoes ? m.filter(y => !y.id.startsWith('local_')) : m), ...t.messages.filter(x => !m.some(y => y.id === x.id))]);
  };
  const send = async (text: string, selected?: string[]) => {
    if (!sid || busy) return;
    if (text) setMsgs(m => [...m, { id: `local_${Date.now()}`, speaker: 'student', speaker_name: '나', text }]);
    setQ('');
    setBusy(true);
    setErr(null);
    try { apply(await api().sendMessage(sid, text, selected)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const leave = async () => {
    if (!sid) return;
    setLeaveAsk(false);
    setBusy(true);
    try { apply(await api().leave(sid)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const onDiagramEnd = (r: ActionResponse) => { setDiagram(false); if (r.turn) apply(r.turn); else load(); };

  if (!turn && !err) return <Screen back title="훈장님"><Loading text="훈장님을 모시는 중…" /></Screen>;
  const revealing = shown < msgs.length;
  const mode = revealing ? 'wait' : turn?.ui.mode ?? 'chat';
  // 머리글은 지금 말하고 있는 사람(마지막으로 뜬 스승 말풍선)
  const lastSpeaker = msgs.slice(0, shown).reverse().find(m => m.speaker !== 'student')?.speaker;
  const persona = (revealing ? lastSpeaker ?? 'hunjang' : turn?.persona ?? 'hunjang') as Exclude<Speaker, 'student'>;
  const seen = new Set<Speaker>();
  const plan = turn?.lesson_plan?.lessons ?? [];
  const canType = mode === 'chat' && !busy;

  return (
    <Screen back onBack={() => (mode === 'ended' || mode === 'reevaluated' ? nav('/history') : setLeaveAsk(true))} sun={false}
      title={<><span className={`avatar av-${persona}`}>{PERSONA[persona].ch}</span>{PERSONA[persona].name}</>}
      bottom={mode === 'confirm_start' ? (
        <button className="btn dark" disabled={busy} onClick={() => send(turn?.ui.confirm_label || '네')}>{turn?.ui.confirm_label || '네, 배우겠습니다'}</button>
      ) : mode === 'chat' || mode === 'choose_items' || mode === 'wait' ? (
        <div className="inputbar"><input disabled={!canType} value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && q.trim() && send(q.trim())} placeholder={mode === 'choose_items' ? '위에서 배울 항목을 고르세요' : `${PERSONA[persona].name}께 말해 보세요`} /><button className="send" disabled={!canType || !q.trim()} onClick={() => send(q.trim())}>↑</button></div>
      ) : undefined}>
      {plan.length > 0 && !revealing && (
        <div className="tabs" style={{ marginBottom: 4 }}>
          {plan.map(l => <span key={l.lesson_id} className={`chip ${l.status === 'active' ? 'on' : ''}`} style={{ opacity: l.status === 'done' ? .55 : 1 }}>{l.status === 'done' ? '✓ ' : ''}{l.teacher_name} · {l.items.join('·')}</span>)}
        </div>
      )}
      <div className="chat">
        {msgs.slice(0, shown).map((m, i) => {
          const first = m.speaker !== 'student' && m.speaker !== 'hunjang' && !seen.has(m.speaker);
          seen.add(m.speaker);
          return (
            <div key={m.id + i} style={{ display: 'contents' }}>
              {first && <TeacherCard sp={m.speaker as 'expression'} />}
              <Bubble m={m} />
              {i === 0 && firstScores.length > 0 && <ScoreCard scores={firstScores} onMore={() => subId && nav(`/result/${subId}`)} />}
            </div>
          );
        })}
        {(busy || (revealing && msgs[shown].speaker !== 'student')) && <div className="bubble them"><span className="typing"><i /><i /><i /></span></div>}
        {err && <ErrorBox error={err} onRetry={() => setErr(null)} />}

        {mode === 'choose_items' && turn?.ui.candidates && (
          <div className="card">
            <div className="small muted" style={{ marginBottom: 8 }}>배우고 싶은 항목을 고르세요 (여러 개 가능)</div>
            <div className="chips">
              {turn.ui.candidates.map(c => (
                <button key={c.item} className={`chip ${picked.includes(c.item) ? 'on' : ''}`} onClick={() => setPicked(p => p.includes(c.item) ? p.filter(x => x !== c.item) : [...p, c.item])}>
                  {c.item} <span style={{ opacity: .7 }}>{c.label}</span>
                </button>
              ))}
            </div>
            <button className="btn dark sm" style={{ marginTop: 12 }} disabled={busy} onClick={() => { send('', picked); setPicked([]); }}>{picked.length ? `${picked.length}개 고르기` : '고르지 않고 마치기'}</button>
          </div>
        )}
        {mode === 'structure_lesson' && (
          <div className="card" style={{ textAlign: 'center' }}>
            {!msgs.some(m => m.speaker === 'structure') && <div style={{ margin: '-16px -16px 12px' }}><TeacherCard sp="structure" /></div>}
            <div className="small muted" style={{ marginBottom: 8 }}>내 글의 짜임을 도형과 화살표로 그려 보는 수업이에요</div>
            <button className="btn dark" onClick={() => setDiagram(true)}>이이 선생과 도식 수업 시작하기</button>
          </div>
        )}
        {mode === 'revision_offer' && (
          <div className="card">
            <div className="small muted" style={{ marginBottom: 8 }}>수업을 마쳤어요. 배운 것을 살려 글을 고치면 다시 평가받을 수 있어요.</div>
            <div className="row">
              <button className="btn light sm" onClick={() => setLeaveAsk(true)}>서당 나가기</button>
              <button className="btn dark sm" onClick={() => nav(`/revise/${sid}`, { state: { text: turn?.ui.essay_text } })}>글 고치기</button>
            </div>
          </div>
        )}
        {mode === 'reevaluated' && turn?.ui.before && turn.ui.after && (
          <div className="card">
            <div className="small" style={{ color: 'var(--red)', fontWeight: 700, marginBottom: 6 }}>재평가 결과</div>
            {turn.ui.after.map((a, i) => {
              const b = turn.ui.before!.find(x => x.item === a.item) ?? turn.ui.before![i];
              const up = a.score > (b?.score ?? 0);
              return (
                <div key={a.item} className="row small" style={{ padding: '3px 0', borderBottom: '1px dashed var(--line)' }}>
                  <span>{a.item}</span>
                  <span style={{ textAlign: 'right', flex: 'none' }}>{b?.label} → <b style={{ color: up ? 'var(--red)' : undefined }}>{a.label}</b>{up ? ' ▲' : ''}</span>
                </div>
              );
            })}
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn light sm" onClick={() => nav('/history')}>답안 제출 이력</button>
              {turn.ui.new_submission_id && <button className="btn dark sm" onClick={() => nav(`/result/${turn.ui.new_submission_id}`)}>평가 보기</button>}
            </div>
          </div>
        )}
        {mode === 'ended' && (
          <div className="row">
            <button className="btn light sm" onClick={() => nav('/history')}>답안 제출 이력</button>
            <button className="btn dark sm" onClick={() => nav('/seodang')}>새 논제 받기</button>
          </div>
        )}
        <div ref={end} />
      </div>
      {diagram && turn?.ui.lesson_id && <Portal><DiagramBoard lessonId={turn.ui.lesson_id} initial={turn.ui.view} onClose={() => setDiagram(false)} onEnded={onDiagramEnd} /></Portal>}
      {leaveAsk && <Dialog title="서당을 나갈까요?" body="오늘 수업을 마치고 나가요. 이 답안은 답안 제출 이력에서 다시 서당으로 가져올 수 있어요." ok="나가기" cancel="더 배우기" onCancel={() => setLeaveAsk(false)} onOk={leave} />}
    </Screen>
  );
}
