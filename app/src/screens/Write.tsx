// 원고지 답안 작성(과거시험·서당 공통) + 메모봇
import { useEffect, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import Wongoji from '../components/Wongoji';
import { MemoBar, MemoTab, useMemos } from '../components/Memo';
import { memoSessionId } from '../api/services';
import { Dialog, Screen, Sheet } from '../components/ui';
import { isClosed, useNow } from '../data/gwageoWeek';
import { getDraft, setDraft, type Draft } from '../store';

export default function Write() {
  const nav = useNavigate();
  const [d, setD] = useState<Draft | null>(getDraft());
  const [confirm, setConfirm] = useState(false);
  const [showTopic, setShowTopic] = useState(false);
  const [leave, setLeave] = useState(false);
  // 마감(그 회차 일요일 23:59)이 지난 과거시험 글은 읽기 전용
  const now = useNow();
  const closed = d?.source === 'gwageo' && !!d.week && isClosed(d.week, now);
  // 답안 화면이 열리면 메모봇 세션 시작(이 답안 기준 id, 과거시험은 5회 제한)
  const memo = useMemos(d && !closed ? { id: memoSessionId(d.source, d.topic.id), mode: d.source === 'gwageo' ? 'gwageo' : 'seodang', problem: d.topic.text } : null);
  useEffect(() => { if (!d) nav('/', { replace: true }); }, [d, nav]);
  useEffect(() => { if (!d || closed) return; const t = setTimeout(() => setDraft(d), 400); return () => clearTimeout(t); }, [d, closed]);
  if (!d) return null;
  const gw = d.source === 'gwageo';
  const title = gw ? '과거시험 답안' : '서당 · 글쓰기';
  return (
    <Screen back onBack={() => (closed ? nav(-1) : setLeave(true))} title={title} sun={false}
      right={<button className="pillbtn" onClick={() => setShowTopic(true)}>논제</button>}
      bottom={closed ? <button className="btn dark" disabled>마감된 회차예요</button> : <>
        <MemoBar {...memo} />
        <button className="btn dark" disabled={d.text.replace(/\s/g, '').length < 10} onClick={() => setConfirm(true)}>{gw ? '답안 제출하기' : '제출하고 평가받기'}</button>
      </>}>
      <button className="card" style={{ width: '100%', textAlign: 'left', padding: '10px 14px', marginBottom: 10, display: 'flex', gap: 8 }} onClick={() => setShowTopic(true)}>
        <b style={{ color: 'var(--red)', flex: 'none' }} className="small">논제</b>
        <span className="serif small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{d.topic.text}</span>
      </button>
      {closed && <div className="notice" style={{ marginBottom: 10 }}>마감된 회차예요. 글을 고치거나 제출할 수 없어요.</div>}
      <Wongoji readOnly={closed} value={d.text} onChange={text => setD({ ...d, text })} target={d.topic.length} uncertain={d.inputMethod === 'ocr' ? d.uncertain : []}
        note={closed ? '읽기 전용' : d.inputMethod === 'ocr' ? '사진에서 가져옴' : '임시저장됨'} minRows={14} />
      {!closed && <MemoTab memos={memo.memos} />}
      {showTopic && <Sheet onClose={() => setShowTopic(false)}><div className="small muted">논제</div><div className="serif" style={{ fontSize: 16, fontWeight: 600, margin: '6px 0 16px', whiteSpace: 'pre-line' }}>{d.topic.text}</div><button className="btn light sm" onClick={() => setShowTopic(false)}>닫기</button></Sheet>}
      {confirm && !closed && (
        <Sheet onClose={() => setConfirm(false)}>
          <div className="small muted">{gw ? '과거시험' : '서당'} · {d.text.replace(/\s/g, '').length}자 작성</div>
          <h3 className="serif" style={{ margin: '4px 0 14px', fontSize: 20 }}>{gw ? '답안을 제출할까요?' : '글을 내고 평가받을까요?'}</h3>
          {gw && <div className="notice" style={{ marginBottom: 12 }}>과거시험은 회차마다 한 번만 낼 수 있어요. 제출하면 메모는 사라져요.</div>}
          <div className="list">
            <button className="btn dark" onClick={() => { setDraft(d); nav('/evaluating', { replace: true }); }}>{gw ? '제출하기' : '제출하고 평가·수업 받기'}</button>
            <button className="btn light" onClick={() => setConfirm(false)}>더 써 볼게요</button>
          </div>
        </Sheet>
      )}
      {leave && !closed && <Dialog title="나갈까요?" body="쓰던 글은 임시저장돼요." ok="나가기" cancel="계속 쓰기" onCancel={() => setLeave(false)} onOk={() => { setDraft(d); nav(-1); }} />}
    </Screen>
  );
}
