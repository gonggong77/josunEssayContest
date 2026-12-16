import { useNavigate } from 'react-router-dom';
import { WEEKLY_CHAEKMUN } from '../data/sample';
import { currentWeek, deadlineLabel, hanjaNum, isClosed, splitChaekmun, useNow, weekIndex } from '../data/gwageoWeek';
import { Screen, useMoreBelow } from '../components/ui';
import { gwageoDone, gwageoDrafts, purgeClosedDrafts, setDraft } from '../store';
import { useToast } from '../components/ui';
import { isGuest } from '../api/config';
import { useEffect, useState, type CSSProperties, type ReactNode } from 'react';

const topicOf = (week: number) => WEEKLY_CHAEKMUN[weekIndex(week, WEEKLY_CHAEKMUN.length)];

export default function Gwageo() {
  const nav = useNavigate();
  const now = useNow();
  const week = currentWeek(now);
  const closed = isClosed(week, now);
  const t = topicOf(week);
  const done = gwageoDone()[t.id];
  const [toast, show] = useToast();
  const draft = gwageoDrafts()[week];
  const hasDraft = !!draft?.text;
  const { passage, question } = splitChaekmun(t.text);
  useEffect(purgeClosedDrafts, [now]); // 마감이 지난 회차의 임시저장 글 지우기
  useEffect(() => { if (hasDraft) show('작성 중인 글을 임시저장했어요'); }, []); // eslint-disable-line
  const start = () => {
    if (done) { nav(`/result/${done}`); return; }
    setDraft(hasDraft ? { ...draft, week } : { source: 'gwageo', topic: t, text: '', inputMethod: 'typed', week });
    nav('/write');
  };
  return (
    <Screen tabs fill bottom={<button className="btn dark sheen" disabled={closed && !done} onClick={start}>{done ? '내 평가 결과 보기 →' : hasDraft ? '이어 쓰기 →' : '과거시험 치르기 →'}</button>}>
      <Banner round={t.round} />
      {passage && (
        <QBox kind="passage" label="제시문" delay={0.12}>
          <div className="serif qtext">{passage}</div>
          <div className="qorigin">{t.origin}</div>
        </QBox>
      )}
      <QBox kind="question" label="문제" delay={0.2}><div className="serif qtext">{question}</div></QBox>
      <div className="gw-meta rise" style={{ '--d': '.28s' } as CSSProperties}>
        <span>응시 <b>1,284명</b> · 권장 분량 <b>{t.length}자</b></span>
        <span className="tag">{deadlineLabel(week, now)}</span>
      </div>
      <div className="rise" style={{ '--d': '.34s' } as CSSProperties}>
        <div className="row small"><span className="muted">매주 새 책문 · 일주일간 응시</span><span style={{ textAlign: 'right', color: 'var(--red)', fontWeight: 600 }}>제 {t.round}회 / 72회</span></div>
        <div className="bar grow" style={{ marginTop: 6 }}><i style={{ width: `${(t.round / 72) * 100}%`, background: 'var(--red)' }} /></div>
      </div>
      {isGuest() && <button className="notice small" style={{ textAlign: 'left', width: '100%' }} onClick={() => nav('/login')}>손님으로 쓰는 중이에요. 앱을 끄면 기록이 사라져요 · <b>로그인·가입</b></button>}
      {done && <div className="notice">이번 회차는 이미 응시했어요. 과거시험은 회차마다 한 번만 낼 수 있어요.</div>}
      {toast}
    </Screen>
  );
}

// 현수막은 앱을 켠 뒤 처음 볼 때만 펼쳐진다(탭을 오갈 때마다 펼쳐지면 성가시므로)
let bannerUnfurled = false;

// 과거시험 제목 현수막: 장대 + 붉은 천 + 한지 판 + 제비꼬리 밑단 + 양쪽 술
function Banner({ round }: { round: number }) {
  const [unfurl] = useState(() => !bannerUnfurled);
  useEffect(() => { bannerUnfurled = true; }, []);
  const tassel = (side: 'l' | 'r') => (
    <svg className={`tassel ${side}`} viewBox="0 0 40 150" aria-hidden="true">
      <path d="M20 0v50" stroke="#c9a24b" strokeWidth="4" /><circle cx="20" cy="58" r="11" fill="#c9a24b" />
      <path d="M9 68h22l7 80H2z" fill="#b8392a" /><path d="M9 70h22" stroke="#c9a24b" strokeWidth="6" />
      <path d="M14 80v66M20 80v68M26 80v66" stroke="#8f2a1f" strokeWidth="1.5" />
    </svg>
  );
  return (
    <div className={`banner${unfurl ? ' unfurl' : ''}`}>
      <div className="banner-pole" />
      {tassel('l')}{tassel('r')}
      <div className="banner-drop">
      <div className="banner-cloth">
        <div className="banner-panel">
          <div className="banner-hanja serif" aria-hidden="true">第 {[...hanjaNum(round)].join(' ')} 回　科 擧</div>
          <h2 className="serif">제 {round}회 과거시험</h2>
          <div className="banner-sub serif">그대의 생각을 글로 논하라</div>
        </div>
      </div>
      <div className="banner-tail" />
      </div>
    </div>
  );
}

// 제시문·문제 칸: 화면에 다 들어가지 않으면 칸 안에서만 스크롤한다(칸 이름은 고정)
function QBox({ kind, label, delay, children }: { kind: 'passage' | 'question'; label: string; delay: number; children: ReactNode }) {
  const [ref, more] = useMoreBelow<HTMLDivElement>();
  return (
    <section className={`qbox ${kind} rise`} style={{ '--d': `${delay}s` } as CSSProperties} aria-label={label}>
      <div className="qlabel"><span>{label}</span>{more && <span className="qmore">아래로 더 있어요 ↓</span>}</div>
      <div ref={ref} className={`qscroll${more ? ' more' : ''}`}>{children}</div>
    </section>
  );
}
