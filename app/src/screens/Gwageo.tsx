import { useNavigate } from 'react-router-dom';
import { WEEKLY_CHAEKMUN } from '../data/sample';
import { currentWeek, deadlineLabel, isClosed, useNow, weekIndex } from '../data/gwageoWeek';
import { Screen } from '../components/ui';
import { gwageoDone, gwageoDrafts, setDraft, type Draft } from '../store';
import { useToast } from '../components/ui';
import { useEffect } from 'react';

const topicOf = (week: number) => WEEKLY_CHAEKMUN[weekIndex(week, WEEKLY_CHAEKMUN.length)];

export default function Gwageo() {
  const nav = useNavigate();
  const now = useNow();
  const week = currentWeek(now);
  const closed = isClosed(week, now);
  const t = topicOf(week);
  const done = gwageoDone()[t.id];
  const [toast, show] = useToast();
  const drafts = gwageoDrafts();
  const draft = drafts[week];
  const hasDraft = !!draft?.text;
  // 마감된 다른 회차의 임시저장 글(읽기 전용으로 열어 봄)
  const oldDrafts = Object.entries(drafts).map(([w, d]) => ({ w: Number(w), d })).filter(x => x.w !== week && x.d.text && isClosed(x.w, now));
  const open = (d: Draft, w: number) => { setDraft({ ...d, week: w }); nav('/write'); };
  useEffect(() => { if (hasDraft && !closed) show('작성 중인 글을 임시저장했어요'); }, []); // eslint-disable-line
  const start = () => {
    if (done) { nav(`/result/${done}`); return; }
    open(hasDraft ? draft : { source: 'gwageo', topic: t, text: '', inputMethod: 'typed' }, week);
  };
  return (
    <Screen menu bottom={<button className="btn dark" disabled={closed && !done && !hasDraft} onClick={start}>{done ? '내 평가 결과 보기 →' : closed ? (hasDraft ? '임시저장 글 보기 →' : '마감된 회차예요') : hasDraft ? '이어 쓰기 →' : '과거시험 치르기 →'}</button>}>
      <div style={{ marginTop: 34 }}>
        <span className="tag">{deadlineLabel(week, now)}</span>
        <h2 className="serif" style={{ fontSize: 30, margin: '10px 0 4px' }}>제 {t.round}회 과거시험</h2>
        <div className="muted">그대의 생각을 글로 논하라</div>
      </div>
      <div className="card" style={{ marginTop: 22, padding: 20 }}>
        <div className="serif" style={{ color: 'var(--red)', fontSize: 26, lineHeight: 1 }}>“</div>
        <div className="serif" style={{ fontSize: 17, fontWeight: 600, lineHeight: 1.65, whiteSpace: 'pre-line' }}>{t.text}</div>
        <div className="small muted" style={{ marginTop: 8 }}>{t.origin}</div>
        <div className="row" style={{ borderTop: '1px solid var(--line)', marginTop: 14, paddingTop: 10 }}>
          <div><div className="small muted">응시</div><b>1,284명</b></div>
          <div style={{ textAlign: 'right' }}><div className="small muted">권장 분량</div><b>{t.length}자</b></div>
        </div>
      </div>
      <div className="row small" style={{ marginTop: 14 }}><span className="muted">매주 새 책문 · 일주일간 응시</span><span style={{ textAlign: 'right', color: 'var(--red)', fontWeight: 600 }}>제 {t.round}회 / 72회</span></div>
      <div className="bar" style={{ marginTop: 6 }}><i style={{ width: `${(t.round / 72) * 100}%`, background: 'var(--red)' }} /></div>
      {done && <div className="notice" style={{ marginTop: 16 }}>이번 회차는 이미 응시했어요. 과거시험은 회차마다 한 번만 낼 수 있어요.</div>}
      {oldDrafts.length > 0 && (
        <div className="card" style={{ marginTop: 16 }}>
          <div className="small muted" style={{ marginBottom: 8 }}>마감된 회차의 임시저장 글 · 읽기만 할 수 있어요</div>
          <div className="chips">{oldDrafts.map(({ w, d }) => <button key={w} className="chip" onClick={() => open(d, w)}>제 {topicOf(w).round}회 글 보기</button>)}</div>
        </div>
      )}
      {toast}
    </Screen>
  );
}
