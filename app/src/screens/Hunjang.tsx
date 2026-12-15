// 훈장님 수업 화면. 훈장님·표현 스승·구성 스승(이이 선생)·원고지 스승이 각자 말하는 것처럼 보이게 그린다.
import { useEffect, useRef, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/backend';
import type { ActionResponse, ChatMessage, Score, Speaker, TurnResponse } from '../api/types';
import DiagramBoard from '../components/DiagramBoard';
import ErrorBoundary from '../components/ErrorBoundary';
import Face from '../components/Face';
import { Mapae } from '../components/Mapae';
import SeodangSteps from '../components/SeodangSteps';
import { AREA_COLOR, Dialog, ErrorBox, Loading, Portal, Screen, Sheet, scrollToEnd } from '../components/ui';
import { handoff } from '../store';
import { mergeMessages, panelScores, revealDelay, sendWithPolling } from './hunjangModel';

export const PERSONA: Record<Exclude<Speaker, 'student'>, { name: string; ch: string; sub: string; quote: string; items: string[] }> = {
  hunjang: { name: '훈장님', ch: '訓', sub: '서당 훈장', quote: '', items: [] },
  expression: { name: '표현 스승', ch: '表', sub: '표현 스승 · 낱말과 맞춤법', quote: '바른 말과 알맞은 낱말이 글의 옷이오.', items: ['문법', '단어'] },
  structure: { name: '이이 선생', ch: '珥', sub: '구성 스승 · 율곡 이이', quote: '처음 뵙겠소. 글은 뼈대가 서야 바로 서는 법이오. 그대 글의 짜임을 칸과 화살표로 옮겨 함께 살펴봅시다.', items: ['문단 내 구조', '글 구조'] },
  manuscript: { name: '원고지 스승', ch: '稿', sub: '원고지 스승 · 원고지 쓰는 법', quote: '칸에 맞춰 바르게 쓰는 것이 시작이오.', items: ['원고지'] },
};

// 평가 결과를 대화창 위에 고정해 두고 접었다 펼 수 있게 한다. 처음 만날 땐 펼친 채(화면의 1/4~1/3), 이후엔 학생이 고른 상태를 기억한다.
function EvalPanel({ scores, open, onToggle, onMore, revised }: { scores: Score[]; open: boolean; onToggle: () => void; onMore: () => void; revised?: boolean }) {
  const areas = (['표현', '구성', '내용'] as const).map(a => {
    const xs = scores.filter(s => s.area === a).map(s => s.score);
    return { a, avg: xs.reduce((s, x) => s + x, 0) / Math.max(1, xs.length) };
  });
  const min = Math.min(...areas.map(x => x.avg));
  const weak = scores.filter(s => s.score <= 1);
  return (
    <div className={`evalpanel ${open ? 'open' : ''}`}>
      <button className="evalhead" onClick={onToggle} aria-expanded={open}>
        <b>{revised ? '고친 글 평가 결과' : '내 평가 결과'}</b>
        {!open && <span className="mini">{areas.map(x => <span key={x.a}>{x.a}<Mapae score={x.avg} size={16} /></span>)}</span>}
        <span className="caret">{open ? '접기 ▴' : '펼치기 ▾'}</span>
      </button>
      {open && (
        <div className="evalbody">
          {areas.map(x => (
            <div key={x.a} className="evalrow">
              <b style={{ color: x.avg === min ? 'var(--red)' : undefined }}>{x.a}</b>
              <div className="bar grow"><i style={{ width: `${(x.avg / 3) * 100}%`, background: AREA_COLOR[x.a] }} /></div>
              <span style={{ justifySelf: 'end', display: 'inline-flex' }}><Mapae score={x.avg} size={26} /></span>
            </div>
          ))}
          {weak.length > 0 && <div className="small muted">부족한 항목 · {weak.map(w => `${w.item}(${w.label})`).join(', ')}</div>}
          <button className="chip" style={{ alignSelf: 'flex-start' }} onClick={onMore}>평가 자세히 보기 ›</button>
        </div>
      )}
    </div>
  );
}

function TeacherCard({ sp }: { sp: Exclude<Speaker, 'student' | 'hunjang'> }) {
  const p = PERSONA[sp];
  return (
    <div className="card" style={{ textAlign: 'center', padding: 18 }}>
      <div className="small" style={{ color: 'var(--red)' }}>새로운 스승이 입장했어요</div>
      <div style={{ display: 'flex', justifyContent: 'center', margin: '10px auto 6px' }}><Face sp={sp} ch={p.ch} size={64} /></div>
      <div className="serif" style={{ fontSize: 20, fontWeight: 700 }}>{p.name}</div>
      <div className="small muted">{p.sub}</div>
      {p.quote && <div className="notice" style={{ margin: '10px 0 6px', background: '#f6e7df', color: 'var(--ink)' }}>“{p.quote}”</div>}
    </div>
  );
}

// 표현 스승의 "- 「틀린 말」→「고친 말」: 설명" 줄에서 설명 부분을 강조한다
const FIX_LINE = /^(\s*-\s*「[^」]+」\s*→\s*「[^」]+」\s*[:：]\s*)(.+)$/;
function richText(text: string) {
  return text.split('\n').map((line, i, all) => {
    const m = FIX_LINE.exec(line);
    const nl = i < all.length - 1 ? '\n' : '';
    return m ? <span key={i}>{m[1]}<span className="explain">{m[2]}</span>{nl}</span> : <span key={i}>{line}{nl}</span>;
  });
}

// 카톡처럼 긴 말은 앞부분만 보여 주고 "전체보기"로 다 읽게 한다(줄 수는 말풍선 폭 기준 대략으로 센다)
const LINE_CHARS = 21, MAX_LINES = 11;
const isLong = (t: string) => t.split('\n').reduce((n, l) => n + Math.max(1, Math.ceil(l.length / LINE_CHARS)), 0) > MAX_LINES;

function Bubble({ m, cont = false }: { m: ChatMessage; cont?: boolean }) {
  const [full, setFull] = useState(false);
  if (m.speaker === 'student') return <div className="bubble me">{m.text}</div>;
  let text = m.text;
  let tail = '';
  if (m.speaker === 'expression') {
    text = text.replace(/고친 문장에는/g, '고친 문장이나 단어에는');
    // "그럼 이 문장을 직접 바르게 고쳐 써 보시구려: ..."는 따로 말풍선으로 뗀다
    const k = text.search(/\n\s*그럼 이 문장/);
    if (k > 0) { tail = text.slice(k).trim(); text = text.slice(0, k); }
  }
  const cls = `bubble them sp-${m.speaker}`;
  const name = m.speaker_name || PERSONA[m.speaker].name;
  const body = m.speaker === 'expression' ? richText(text) : text;
  const long = isLong(text);
  // 카톡처럼: 왼쪽 프사, 위에 이름, 아래 말풍선. 같은 사람이 이어 말하면 프사·이름 없이 말풍선만
  return (
    <>
      <div className="msg">
        {cont ? <span className="face-gap" /> : <Face sp={m.speaker} ch={PERSONA[m.speaker].ch} />}
        <div className="col">
          {!cont && <div className="name">{name}</div>}
          <div className={cls}>
            {long ? <>
              <div className="clamp">{body}</div>
              <button className="more" onClick={() => setFull(true)}>전체보기 ›</button>
            </> : body}
          </div>
        </div>
      </div>
      {tail && <div className="msg"><span className="face-gap" /><div className="col"><div className={cls}>{tail}</div></div></div>}
      {full && <Sheet drag onClose={() => setFull(false)}>
        <div className="sheet-who"><Face sp={m.speaker} ch={PERSONA[m.speaker].ch} size={32} /><b>{name}</b></div>
        <div style={{ whiteSpace: 'pre-wrap', wordBreak: 'keep-all', overflowWrap: 'anywhere', fontSize: 15, lineHeight: 1.65 }}>{body}</div>
      </Sheet>}
    </>
  );
}

export default function Hunjang() {
  const { sid } = useParams();
  const nav = useNavigate();
  const [msgs, setMsgs] = useState<ChatMessage[]>([]);
  const [turn, setTurn] = useState<TurnResponse | null>(null);
  const [firstScores, setFirstScores] = useState<Score[]>([]);
  const [subId, setSubId] = useState<string | undefined>();
  const openKey = `evalOpen:${sid}`;
  const [evalOpen, setEvalOpen] = useState(() => localStorage.getItem(openKey) !== '0'); // 처음엔 펼친 채
  const toggleEval = () => setEvalOpen(o => { localStorage.setItem(openKey, o ? '0' : '1'); return !o; });
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [diagram, setDiagram] = useState(false);
  const [leaveAsk, setLeaveAsk] = useState(false);
  const [shown, setShown] = useState(0); // 화면에 띄운 말풍선 수. 나머지는 하나씩 차례로 띄운다
  const batchStart = useRef(0); // 서버에서 새로 받은 말 묶음의 첫 위치(U6: 첫 말은 바로 띄운다)
  const [reeval, setReeval] = useState<{ after: Score[]; subId?: string } | null>(null); // U5: 재평가 결과를 기억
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
      if (t.ui.after?.length) setReeval({ after: t.ui.after, subId: t.ui.new_submission_id });
    } catch (e) {
      // 서버가 GET을 아직 못 줄 때를 대비해 방금 받은 첫 턴으로 시작
      if (handoff.turn?.session_id === sid) { setTurn(handoff.turn); setMsgs(handoff.turn.messages); setFirstScores(handoff.turn.scores); }
      else setErr((e as Error).message);
    }
  };
  useEffect(() => { load(); }, [sid]); // eslint-disable-line
  // 다음 말풍선: 학생 말은 바로, 스승 말은 '입력 중' 뒤에 글 길이만큼 기다렸다가. 
  useEffect(() => {
    if (shown >= msgs.length) return;
    const m = msgs[shown];
    const ms = revealDelay(m, shown === batchStart.current);
    const t = setTimeout(() => setShown(n => n + 1), ms);
    return () => clearTimeout(t);
  }, [shown, msgs]);
  useEffect(() => { scrollToEnd(end.current); }, [shown, busy, turn?.ui.mode]);

  // 서버 말을 화면 목록에 id로 중복 없이 합친다(POST 응답이든, 도는 중에 GET으로 받은 것이든)
  const mergeIn = (incoming: ChatMessage[]) => setMsgs(m => {
    const next = mergeMessages(m, incoming);
    if (next === m) return m;
    // 새로 붙은 첫 스승 말 위치: 이 말은 바로 띄운다(학생 말은 원래 바로 뜬다)
    const have = new Set(m.map(x => x.id));
    const k = next.findIndex(x => !have.has(x.id) && x.speaker !== 'student');
    if (k >= 0) batchStart.current = k;
    return next;
  });
  const apply = (t: TurnResponse) => {
    setTurn(t);
    if (t.ui.after?.length) setReeval({ after: t.ui.after, subId: t.ui.new_submission_id });
    mergeIn(t.messages);
  };
  const send = async (text: string, selected?: string[]) => {
    if (!sid || busy) return;
    if (text) setMsgs(m => [...m, { id: `local_${Date.now()}`, speaker: 'student', speaker_name: '나', text }]);
    setQ('');
    setBusy(true);
    setErr(null);
    // 맞춤법 검사·도식 변환이 끼면 POST가 10초 넘게 걸리므로, 그동안 GET으로 이미 들어온 말을 먼저 보인다(U6)
    try { apply(await sendWithPolling(() => api().sendMessage(sid, text, selected), () => api().getSession(sid), mergeIn)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const leave = async () => {
    if (!sid) return;
    setLeaveAsk(false);
    setBusy(true);
    try { apply(await api().leave(sid)); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  const onDiagramEnd = (r: ActionResponse) => { setDiagram(false); if (r.turn) apply(r.turn); else load(); };

  if (!turn && !err) return <Screen back title="서당" sub={<SeodangSteps step={3} />}><Loading text="훈장님을 모시는 중…" /></Screen>;
  const revealing = shown < msgs.length;
  const mode = revealing ? 'wait' : turn?.ui.mode ?? 'chat';
  // 머리글은 지금 말하고 있는 사람(마지막으로 뜬 스승 말풍선)
  const lastSpeaker = msgs.slice(0, shown).reverse().find(m => m.speaker !== 'student')?.speaker;
  const persona = (revealing ? lastSpeaker ?? 'hunjang' : turn?.persona ?? 'hunjang') as Exclude<Speaker, 'student'>;
  const seen = new Set<Speaker>();
  const plan = turn?.lesson_plan?.lessons ?? [];
  const canType = mode === 'chat' && !busy;
  // 고르기 카드·'네, 배우겠습니다' 버튼은 누른 순간 할 일을 다 했으므로, 서버 답(스승을 모셔 오는 동안)을 기다리는 동안에는 숨긴다
  const choosing = mode === 'choose_items' && !busy;
  const confirming = mode === 'confirm_start' && !busy;
  const panel = panelScores(firstScores, turn, reeval);

  return (
    <Screen back onBack={() => (mode === 'ended' || mode === 'reevaluated' ? nav('/history') : setLeaveAsk(true))} sun={false}
      sub={<>
        <SeodangSteps step={mode === 'revision_offer' || mode === 'reevaluated' || mode === 'ended' ? 4 : 3} />
        {panel.scores.length > 0 && <EvalPanel scores={panel.scores} revised={panel.revised} open={evalOpen} onToggle={toggleEval} onMore={() => { const id = panel.submissionId ?? subId; if (id) nav(`/result/${id}`); }} />}
      </>}
      title="서당"
      bottom={confirming ? (
        <button className="btn dark" disabled={busy} onClick={() => send(turn?.ui.confirm_label || '네')}>{turn?.ui.confirm_label || '네, 배우겠습니다'}</button>
      ) : mode === 'chat' || mode === 'choose_items' || mode === 'wait' || busy ? (
        <div className="inputbar"><input disabled={!canType} value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && q.trim() && send(q.trim())} placeholder={choosing ? '위에서 배울 항목을 고르세요' : `${PERSONA[persona].name}께 말해 보세요`} /><button className="send" disabled={!canType || !q.trim()} onClick={() => send(q.trim())}>↑</button></div>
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
              <Bubble m={m} cont={!first && i > 0 && msgs[i - 1].speaker === m.speaker} />
            </div>
          );
        })}
        {(busy || (revealing && msgs[shown].speaker !== 'student')) && <div className="msg"><span className="face-gap" /><div className="bubble them"><span className="typing"><i /><i /><i /></span></div></div>}
        {err && <ErrorBox error={err} onRetry={() => setErr(null)} />}

        {choosing && turn?.ui.candidates && (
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
            <div className="small muted" style={{ marginBottom: 8 }}>내 글의 짜임을 칸과 화살표로 그려 보는 수업이에요</div>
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
              const diff = a.score - (b?.score ?? a.score);
              // 오른 항목은 빨간 글씨, 내려간 항목은 파란 글씨, 그대로면 검은 글씨
              const color = diff > 0 ? 'var(--red)' : diff < 0 ? 'var(--blue)' : undefined;
              return (
                <div key={a.item} className="row small" style={{ padding: '3px 0', borderBottom: '1px dashed var(--line)', alignItems: 'center' }}>
                  <span style={{ color, fontWeight: diff ? 600 : undefined }}>{a.item}</span>
                  <span style={{ flex: 'none', display: 'inline-flex', alignItems: 'center', gap: 6 }}>
                    {b && <Mapae score={b.score} size={22} />}{b && <span className="muted">→</span>}<Mapae score={a.score} size={22} />
                  </span>
                </div>
              );
            })}
            <div className="row" style={{ marginTop: 12 }}>
              <button className="btn light sm" onClick={() => nav('/history')}>글 제출 이력</button>
              {turn.ui.new_submission_id && <button className="btn dark sm" onClick={() => nav(`/result/${turn.ui.new_submission_id}`)}>평가 보기</button>}
            </div>
          </div>
        )}
        {mode === 'ended' && (
          <div className="row">
            <button className="btn light sm" onClick={() => nav('/history')}>글 제출 이력</button>
            <button className="btn dark sm" onClick={() => nav('/seodang')}>새 논제 받기</button>
          </div>
        )}
        <div ref={end} />
      </div>
      {diagram && turn?.ui.lesson_id && <Portal>
        <ErrorBoundary fallback={(e, reset) => (
          <div className="phone" style={{ position: 'absolute', inset: 0, zIndex: 40, maxWidth: 'none' }}>
            <div className="header"><div><button className="iconbtn" onClick={() => { reset(); setDiagram(false); }} aria-label="닫기">✕</button></div><h1>도식 수업</h1><div className="right" /></div>
            <div className="content">
              <div className="err" role="alert">도식을 그리다 문제가 생겼어요. 수업 내용은 서버에 그대로 남아 있으니 다시 열어 보세요.<div className="small" style={{ marginTop: 6, opacity: .7 }}>{e.message}</div></div>
              <div className="row" style={{ marginTop: 12 }}>
                <button className="btn light sm" onClick={() => { reset(); setDiagram(false); }}>대화로 돌아가기</button>
                <button className="btn dark sm" onClick={reset}>다시 열기</button>
              </div>
            </div>
          </div>
        )}>
          <DiagramBoard lessonId={turn.ui.lesson_id} initial={turn.ui.view} submissionId={subId ?? turn.submission_id} onClose={() => setDiagram(false)} onEnded={onDiagramEnd} />
        </ErrorBoundary>
      </Portal>}
      {leaveAsk && <Dialog title="서당을 나갈까요?" body="오늘 수업을 마치고 나가요. 이 답안은 글 제출 이력에서 다시 서당으로 가져올 수 있어요." ok="나가기" cancel="더 배우기" onCancel={() => setLeaveAsk(false)} onOk={leave} />}
    </Screen>
  );
}
