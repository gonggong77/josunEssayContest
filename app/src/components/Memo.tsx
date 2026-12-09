// 메모봇: 답안 화면 아래 질문창 + 옆 '메모' 탭. 싱글턴(1문 1답), 답안을 내면 메모는 지워진다.
import { useState } from 'react';
import { askMemo } from '../api/services';
import { getMemos, setMemos, type MemoItem } from '../store';
import { Portal, Sheet } from './ui';

export function useMemos() {
  const [memos, set] = useState<MemoItem[]>(getMemos());
  const add = (m: MemoItem) => { const next = [m, ...memos]; set(next); setMemos(next); };
  return { memos, add };
}

export function MemoBar({ memos, add }: ReturnType<typeof useMemos>) {
  const [q, setQ] = useState('');
  const [busy, setBusy] = useState(false);
  const [answer, setAnswer] = useState<MemoItem | null>(null);
  const ask = async () => {
    if (!q.trim() || busy) return;
    setBusy(true);
    const r = await askMemo(q.trim());
    const m: MemoItem = { ...r, at: new Date().toISOString() };
    if (!r.refused) add(m);
    setAnswer(m);
    setQ('');
    setBusy(false);
  };
  return (
    <>
      <div className="inputbar">
        <span className="avatar av-hunjang" style={{ background: 'var(--red-soft)', color: 'var(--red)' }}>메</span>
        <input value={q} onChange={e => setQ(e.target.value)} onKeyDown={e => e.key === 'Enter' && ask()} placeholder="메모봇에게 배경지식 묻기 (예: 책문이 뭐야?)" />
        <button className="send" disabled={!q.trim() || busy} onClick={ask}>{busy ? '…' : '↑'}</button>
      </div>
      <div className="small muted" style={{ marginTop: -4, paddingLeft: 8 }}>고유명사·사실 정보만 답해요. 글쓰기 방법은 알려드리지 않아요. ({memos.length}개 저장됨)</div>
      {answer && (
        <Sheet onClose={() => setAnswer(null)}>
          <div className="row" style={{ alignItems: 'center', marginBottom: 10 }}>
            <div style={{ flex: 'none' }} className="avatar av-bot">메</div>
            <div><b>메모봇</b><div className="small muted">배경지식만 알려드려요 · 한 번에 하나씩 묻고 답해요</div></div>
          </div>
          <div className="bubble me" style={{ marginLeft: 'auto', marginBottom: 10 }}>{answer.q}</div>
          <div className="card" style={{ fontSize: 14 }}>{answer.a}</div>
          <div className="small" style={{ color: answer.refused ? 'var(--ink2)' : 'var(--red)', margin: '10px 0' }}>
            {answer.refused ? '이 질문은 메모로 남기지 않았어요.' : `✓ 답변이 메모로 저장됐어요 (메모 ${memos.length})`}
          </div>
          <div className="notice" style={{ background: '#efe7da', color: 'var(--ink2)', marginBottom: 12 }}>이런 질문은 답하지 않아요 · 일반 단어의 뜻, 글 구조, 글을 잘 쓰는 방법 등 답안의 품질에 관여하는 질문</div>
          <div className="row">
            <button className="btn light sm" onClick={() => setAnswer(null)}>다른 것 묻기</button>
            <button className="btn red sm" onClick={() => setAnswer(null)}>글 쓰러 가기</button>
          </div>
        </Sheet>
      )}
    </>
  );
}

export function MemoTab({ memos }: { memos: MemoItem[] }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button onClick={() => setOpen(true)} style={{ position: 'absolute', right: 0, top: 220, zIndex: 5, background: '#221e1c', color: '#fff', borderRadius: '12px 0 0 12px', padding: '10px 4px', fontSize: 12, lineHeight: 1.3, writingMode: 'vertical-rl', whiteSpace: 'nowrap' }}>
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
                </div>
              ))}
            </div>
          </div>
        </Portal>
      )}
    </>
  );
}

export function ago(iso: string) {
  const s = (Date.now() - new Date(iso).getTime()) / 1000;
  if (s < 60) return '방금 전';
  if (s < 3600) return `${Math.floor(s / 60)}분 전`;
  if (s < 86400) return `${Math.floor(s / 3600)}시간 전`;
  return new Date(iso).toLocaleDateString('ko-KR');
}
