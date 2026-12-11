// 원고지 답안 작성(과거시험·서당 공통) + 메모봇
import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useNavigationType } from 'react-router-dom';
import Wongoji from '../components/Wongoji';
import { MemoBar, MemoTab, useMemos } from '../components/Memo';
import { memoSessionId } from '../api/services';
import { Dialog, Screen, Sheet } from '../components/ui';
import { daysLeft, deadlineLabel, isClosed, useNow } from '../data/gwageoWeek';
import { getDraft, memoKey, purgeClosedDrafts, setDraft, type Draft } from '../store';

// 사진을 찍고 돌아오면 이 화면이 뒤로가기 기록에 겹친다. "나가기"를 누르면 겹친 화면은 건너뛴다.
let leaving = false;

export default function Write() {
  const nav = useNavigate();
  const navType = useNavigationType();
  const { key } = useLocation();
  useEffect(() => {
    if (navType !== 'POP') leaving = false;
    else if (leaving) nav(-1);
  }, [key]); // eslint-disable-line
  const [d, setD] = useState<Draft | null>(getDraft());
  const [confirm, setConfirm] = useState(false);
  const [showTopic, setShowTopic] = useState(false);
  const [leave, setLeave] = useState(false);
  const [askPhoto, setAskPhoto] = useState(false);
  // 마감(그 회차 일요일 23:59)이 지나면 임시저장 글을 지우고 메인 화면으로 간다
  const now = useNow();
  const closed = d?.source === 'gwageo' && !!d.week && isClosed(d.week, now);
  // 답안 화면이 열리면 메모봇 세션 시작(이 답안 기준 id, 과거시험은 5회 제한)
  const memo = useMemos(d ? memoKey(d) : '', d && !closed ? { id: memoSessionId(d.source, d.topic.id), mode: d.source === 'gwageo' ? 'gwageo' : 'seodang', problem: d.topic.text } : null);
  useEffect(() => { if (closed) purgeClosedDrafts(); if (!d || closed) nav('/', { replace: true }); }, [d, closed, nav]);
  useEffect(() => { if (!d || closed) return; const t = setTimeout(() => setDraft(d), 400); return () => clearTimeout(t); }, [d, closed]);
  if (!d || closed) return null;
  const gw = d.source === 'gwageo';
  const photo = () => { setDraft(d); nav('/ocr', { state: { topic: d.topic, categoryName: d.categoryName } }); };
  const title = gw ? '과거시험 답안' : '서당 · 글쓰기';
  return (
    <Screen back onBack={() => setLeave(true)} title={title} sun={false}
      right={!gw && <button className="camera" aria-label="사진으로 답안 내기" onClick={() => (d.text.trim() ? setAskPhoto(true) : photo())}>📷</button>}
      bottom={<>
        <MemoBar {...memo} />
        <button className="btn dark" disabled={d.text.replace(/\s/g, '').length < 10} onClick={() => setConfirm(true)}>{gw ? '답안 제출하기' : '제출하고 평가받기'}</button>
      </>}>
      <button className="card" style={{ width: '100%', textAlign: 'left', padding: '10px 14px', marginBottom: 10, display: 'flex', gap: 8 }} onClick={() => setShowTopic(true)}>
        <b style={{ color: 'var(--red)', flex: 'none' }} className="small">논제</b>
        <span className="serif small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{d.topic.text}</span>
      </button>
      {gw && d.week && (daysLeft(d.week, now) <= 1
        ? <div className="notice" style={{ marginBottom: 10, background: 'var(--red)', color: '#fff', fontSize: 14, fontWeight: 700 }}>{deadlineLabel(d.week, now)} · 제출하지 않은 글은 마감 후 사라져요</div>
        : <div className="small muted" style={{ marginBottom: 8 }}>제출하지 않은 글은 마감 후 사라져요</div>)}
      <Wongoji value={d.text} onChange={text => setD({ ...d, text })} target={d.topic.length} uncertain={d.inputMethod === 'ocr' ? d.uncertain : []}
        note={d.inputMethod === 'ocr' ? '사진에서 가져옴' : '임시저장됨'} minRows={14} />
      <MemoTab memos={memo.memos} />
      {showTopic && <Sheet onClose={() => setShowTopic(false)}><div className="small muted">논제</div><div className="serif" style={{ fontSize: 16, fontWeight: 600, margin: '6px 0 16px', whiteSpace: 'pre-line' }}>{d.topic.text}</div><button className="btn light sm" onClick={() => setShowTopic(false)}>닫기</button></Sheet>}
      {confirm && (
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
      {askPhoto && <Dialog title="사진으로 답안을 낼까요?" body="사진으로 바꾸면 쓰던 글이 사라져요." ok="사진 찍기" cancel="계속 쓰기" onCancel={() => setAskPhoto(false)} onOk={photo} />}
      {leave && <Dialog title="나갈까요?" body="쓰던 글은 임시저장돼요." ok="나가기" cancel="계속 쓰기" onCancel={() => setLeave(false)} onOk={() => { setDraft(d); leaving = true; nav(-1); }} />}
    </Screen>
  );
}
