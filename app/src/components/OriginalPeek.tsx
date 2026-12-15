// 도식 수업 중 내 글 원문 보기: 오른쪽 위 작은 동그라미 → 위에서 내려오는 패널(카톡 공지처럼).
// 수업을 받는 답안(고친 글이면 고친 글)을 처음 열 때 한 번 받아 온다. 패널이 위쪽만 덮어서 도식은 아래로 계속 보인다.
import { useEffect, useState } from 'react';
import { api } from '../api/backend';
import type { SubmissionDetail } from '../api/types';
import { Loading, Portal, useMoreBelow } from './ui';

export default function OriginalPeek({ submissionId }: { submissionId?: string }) {
  const [open, setOpen] = useState(false);
  const [d, setD] = useState<SubmissionDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [ref, more] = useMoreBelow<HTMLDivElement>([d, open]);
  const load = () => {
    if (!submissionId) return;
    setErr(null);
    api().getSubmission(submissionId).then(setD).catch(e => setErr((e as Error).message));
  };
  useEffect(() => { if (open && !d) load(); }, [open]); // eslint-disable-line
  if (!submissionId) return null;
  return (
    <>
      <button className={`peek-btn${open ? ' on' : ''}`} aria-label="내 글 원문 보기" aria-expanded={open} onClick={() => setOpen(o => !o)}>
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.9} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5" /><path d="M9 12h7" /><path d="M9 16h5" />
        </svg>
      </button>
      {/* 머리 줄(.header) 안에 두면 그 칸에 갇히므로, 도식 화면(.phone) 전체에 띄운다 */}
      {open && <Portal>
        <div className="peek-scrim" onClick={() => setOpen(false)}>
          <div className="peek-panel" role="dialog" aria-label="내 글 원문" onClick={e => e.stopPropagation()}>
            <div className="peek-head">
              <b>내 글 원문</b>
              {more && <span className="small muted">아래로 더 있어요 ↓</span>}
              <button className="peek-x" aria-label="닫기" onClick={() => setOpen(false)}>✕</button>
            </div>
            {d && (d.topic?.text ?? d.topic_text) && <div className="peek-topic"><span className="tag">논제</span><span className="serif">{d.topic?.text ?? d.topic_text}</span></div>}
            <div ref={ref} className={`peek-text serif${more ? ' more' : ''}`}>
              {d ? d.text : err ? <div className="err">{err} <button className="small" style={{ textDecoration: 'underline' }} onClick={load}>다시 불러오기</button></div> : <Loading />}
            </div>
          </div>
        </div>
      </Portal>}
    </>
  );
}
