// 메모봇: 답안 화면 아래 질문창 + 옆 '메모' 탭. 싱글턴(1문 1답). 메모는 논제마다 따로 저장되고(key), 답안을 내면 그 논제의 메모만 지워진다.
// 답안 화면이 열리면 메모봇 세션을 시작한다(과거시험 5회 제한, 서당 제한 없음). session이 아직 없으면(불러오는 중) 질문을 막는다.
// 학생 공통 기본 세션('<학생ID>:memo')은 쓰지 않는다: 논제 없이 묻게 되고 글마다 메모·횟수가 섞인다(QA 12/15 N1).
import { useEffect, useRef, useState } from 'react';
import { askMemo, startMemo, type MemoMode } from '../api/services';
import { getMemos, setMemos, type MemoItem } from '../store';
import { Portal, Sheet } from './ui';

export interface MemoSession { id: string; mode: MemoMode; problem: string }

export function useMemos(key: string, session: MemoSession | null) {
  const [memos, set] = useState<MemoItem[]>(() => getMemos(key));
  const [remaining, setRemaining] = useState<number | null>(null);
  const sessionId = session?.id ?? null;
  useEffect(() => {
    if (!session) return;
    startMemo(session.id, session.mode, session.problem).then(r => setRemaining(r.remaining)).catch(() => {});
  }, [session?.id]); // eslint-disable-line
  const add = (m: MemoItem) => { const next = [m, ...getMemos(key)]; set(next); setMemos(key, next); };
  return { memos, add, sessionId, remaining, setRemaining };
}

// 포스트잇 모양 메모봇 아이콘
function MemoIcon() {
  return (
    <svg width="26" height="26" viewBox="0 0 26 26" style={{ flex: 'none' }} aria-hidden="true">
      <path d="M3 3h20v13l-7 7H3z" fill="#ffd95a" />
      <path d="M23 16h-7v7z" fill="#dda92f" />
      <path d="M7 9h12M7 13.5h8" stroke="#8a6512" strokeWidth="1.6" strokeLinecap="round" />
    </svg>
  );
}

// 종이비행기 모양 보내기 아이콘
function SendIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" style={{ marginLeft: 1 }} aria-hidden="true">
      <path d="M3.5 4 21 12 3.5 20l1.8-6.6L14 12 5.3 10.6z" fill="currentColor" stroke="currentColor" strokeWidth="1.6" strokeLinejoin="round" />
    </svg>
  );
}

export function MemoBar({ memos, add, sessionId, remaining, setRemaining }: ReturnType<typeof useMemos>) {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const sending = useRef(false); // 버튼이 잠긴 모습으로 바뀌기 전에 또 눌러도 한 번만 보낸다
  // 답변 창. answer가 없으면 답을 기다리는 중
  const [sheet, setSheet] = useState<{ q: string; answer?: MemoItem & { keep: boolean } } | null>(null);
  const answer = sheet?.answer;
  const used = remaining === 0; // 과거시험 5번을 다 씀
  const ask = async () => {
    const text = q.trim();
    if (!text || sending.current || used || !sessionId) return;
    sending.current = true;
    setBusy(true);
    setSheet({ q: text });
    try {
      const r = await askMemo(sessionId, text);
      const m: MemoItem = { id: r.id, q: r.q, a: r.a, refused: r.refused, at: new Date().toISOString(), source: r.source };
      if (r.keep) add(m);
      setRemaining(r.remaining);
      setSheet({ q: m.q, answer: { ...m, keep: r.keep } });
      setQ(cur => cur.trim() === text ? '' : cur); // 기다리는 동안 새로 쓴 질문은 남긴다
    } catch (e) {
      setSheet({ q: text, answer: { id: `err_${Date.now()}`, q: text, a: (e as Error).message, refused: true, keep: false, at: new Date().toISOString() } });
    } finally { sending.current = false; setBusy(false); }
  };
  // 질문 입력줄. 답 시트가 열리면 시트 안에도 같은 입력줄을 두어, 시트를 닫지 않고 다음 질문을 할 수 있게 한다(QA 12/14 U10)
  const inputBar = (inSheet: boolean) => (
    <div className="memobar" style={inSheet ? { marginTop: 4 } : undefined}>
      <span className="memopic"><MemoIcon /></span>
      <label className="memosay">
        <textarea rows={2} value={q} disabled={used || !sessionId} aria-label={inSheet ? '메모봇에게 다음 질문' : '메모봇에게 질문'} enterKeyHint="send"
          onChange={e => setQ(e.target.value.replace(/\n/g, ' '))} onKeyDown={e => { if (e.key === 'Enter') { e.preventDefault(); ask(); } }}
          placeholder={used ? '메모봇 질문 5번을 다 썼어요' : !sessionId ? '메모봇을 준비하고 있어요' : inSheet ? '이어서 물어보기' : '메모봇에게 배경지식 묻기\n(예: 발해는 어떻게 멸망했어?)'} />
      </label>
      <button className="send" aria-label={inSheet ? '다음 질문 보내기' : '보내기'} disabled={!q.trim() || busy || used || !sessionId} onClick={ask}><SendIcon /></button>
    </div>
  );
  return (
    <>
      {inputBar(false)}
      <div className="small muted" style={{ marginTop: -4, paddingLeft: 8 }}>낱말 뜻과 배경지식만 답해요. 글쓰기는 도와드리지 않아요. ({memos.length}개 저장됨{remaining !== null ? ` · 남은 질문 ${remaining}번` : ''})</div>
      {sheet && (
        <Sheet drag onClose={() => setSheet(null)}>
          <div className="row" style={{ alignItems: 'center', marginBottom: 10 }}>
            <MemoIcon />
            <div><b>메모봇</b><div className="small muted">낱말 뜻과 배경지식을 알려드려요 · 한 번에 하나씩 묻고 답해요</div></div>
          </div>
          <div className="bubble me" style={{ marginLeft: 'auto', marginBottom: 10 }}>{sheet.q}</div>
          <div className="card" style={{ fontSize: 14 }}>{answer ? answer.a : <span className="memowait" role="status" aria-label="답을 찾고 있어요"><i /><i /><i /></span>}</div>
          {answer?.source && <div className="small muted" style={{ marginTop: 6 }}>출처: {answer.source}</div>}
          <div className="small" style={{ color: !answer || answer.refused ? 'var(--ink2)' : 'var(--red)', margin: '10px 0' }}>
            {!answer ? '답을 찾고 있어요' : !answer.keep ? '이 질문은 메모로 남기지 않았어요.' : `✓ 답변이 메모로 저장됐어요 (메모 ${memos.length})`}
          </div>
          {answer && inputBar(true)}
        </Sheet>
      )}
    </>
  );
}

export function MemoTab({ memos }: { memos: MemoItem[] }) {
  const [open, setOpen] = useState(false);
  // 원고지를 스크롤해도 제자리에 있게 휴대폰 틀(.phone)에 붙인다. 틀이 그려진 뒤에 찾아야 해서 한 박자 늦게 보인다
  const [ready, setReady] = useState(false);
  useEffect(() => setReady(true), []);
  if (!ready) return null;
  return (
    <Portal>
      <button onClick={() => setOpen(true)} style={{ position: 'absolute', right: 0, top: 'min(284px, 36%)', zIndex: 5, background: '#221e1c', color: '#fff', borderRadius: '12px 0 0 12px', padding: '10px 4px', fontSize: 12, lineHeight: 1.3, writingMode: 'vertical-rl', whiteSpace: 'nowrap' }}>
        메모 {memos.length > 0 && <span style={{ background: 'var(--red)', borderRadius: 999, padding: '2px 0', marginTop: 4, display: 'inline-block', writingMode: 'horizontal-tb', minWidth: 16, textAlign: 'center' }}>{memos.length}</span>}
      </button>
      {open && (
        <Portal>
          <div className="scrim" onClick={() => setOpen(false)} />
          <div className="drawer right">
            <div className="row" style={{ alignItems: 'center', marginBottom: 10 }}>
              <h2 className="serif" style={{ margin: 0, fontSize: 22 }}>메모 <span style={{ color: 'var(--red)', fontSize: 16 }}>{memos.length}</span></h2>
              <div style={{ flex: 'none' }}><button className="iconbtn" onClick={() => setOpen(false)}>✕</button></div>
            </div>
            <div className="notice" style={{ marginBottom: 12 }}>답안 작성을 마치면 메모는 사라져요. 필요한 내용은 글에 옮겨 적어 두세요.</div>
            <div className="list" style={{ overflowY: 'auto' }}>
              {memos.length === 0 && <div className="muted small">아직 메모가 없어요. 아래 질문창에서 메모봇에게 물어보세요.</div>}
              {memos.map(m => (
                <div key={m.id} className="card">
                  <div className="row" style={{ alignItems: 'baseline' }}><b><span style={{ color: 'var(--red)' }} className="serif">Q</span> {m.q}</b><span style={{ flex: 'none' }} className="small muted">{ago(m.at)}</span></div>
                  <div style={{ fontSize: 13, marginTop: 6, borderTop: '1px solid var(--line)', paddingTop: 6 }}>{m.a}</div>
                  {m.source && <div className="small muted" style={{ marginTop: 4 }}>출처: {m.source}</div>}
                </div>
              ))}
            </div>
          </div>
        </Portal>
      )}
    </Portal>
  );
}

export function ago(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return '방금 전';
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return new Date(iso).toLocaleDateString('ko-KR');
}
