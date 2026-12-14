// 평가 결과(화원·등급·상위 %·총평) / 평가 상세보기 / 내 위치(상위 %)
import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/backend';
import type { Area, SubmissionDetail } from '../api/types';
import { scoreLabel } from '../api/types';
import { GRADES, GRADE_INFO, rankingOf } from '../api/services';
import { RUBRIC } from '../api/rubric';
import Flower from '../components/Flower';
import { AREA_COLOR, Dots, ErrorBox, Loading, Screen, Seal, Sheet } from '../components/ui';

export function useSubmission(id?: string) {
  const [d, setD] = useState<SubmissionDetail | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const load = () => { if (!id) return; setErr(null); api().getSubmission(id).then(setD).catch(e => setErr(e.message)); };
  useEffect(load, [id]);
  return { d, err, reload: load };
}

export default function Result() {
  const { id } = useParams();
  const nav = useNavigate();
  const fromHistory = !!(useLocation().state as { fromHistory?: boolean } | null)?.fromHistory; // 답안 제출 이력에서 열었으면 뒤로 = 이력
  const { d, err, reload } = useSubmission(id);
  const [guide, setGuide] = useState(false);
  if (err) return <Screen back title="평가 결과"><ErrorBox error={err} onRetry={reload} /></Screen>;
  if (!d) return <Screen back title="평가 결과"><Loading /></Screen>;
  const ev = d.eval_json;
  const rank = rankingOf(ev);
  const gw = d.source === 'gwageo';
  const a = { 표현: ev.영역.표현.평균, 구성: ev.영역.구성.평균, 내용: ev.영역.내용.평균 };
  return (
    <Screen title="평가 결과" right={<span />} back onBack={() => (gw && !fromHistory ? nav('/') : nav(-1))}
      bottom={<>
        <button className="btn light" onClick={() => nav(`/result/${id}/detail`)}>평가 상세보기</button>
        {gw ? <button className="btn dark" onClick={() => nav(`/result/${id}/rank`)}>상위 % 자세히 보기 →</button>
          : <button className="btn dark" onClick={() => nav('/history')}>답안 제출 이력으로</button>}
      </>}>
      <Flower areas={a} />
      <div className="row small" style={{ justifyContent: 'center', gap: 14, margin: '4px 0 10px', flex: 'none' }}>
        {(Object.keys(a) as Area[]).map(k => <span key={k} style={{ flex: 'none' }}><span style={{ color: AREA_COLOR[k] }}>●</span> <b>{k}</b> <span className="muted">{a[k].toFixed(1)} / 3</span></span>)}
      </div>
      {gw ? (
        <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 12, margin: '6px 0 14px' }}>
          <span className="serif" style={{ fontSize: 36, fontWeight: 700 }}>{rank.grade}</span>
          <Seal grade={rank.grade} big />
          <div><div className="small muted">응시자 {rank.examinees.toLocaleString()}명 중 상위</div><div className="serif" style={{ color: 'var(--red)', fontSize: 26, fontWeight: 700 }}>{rank.parts[3].top}%</div></div>
          <button className="iconbtn" style={{ width: 28, height: 28, fontSize: 13 }} onClick={() => setGuide(true)}>?</button>
        </div>
      ) : (
        <div style={{ textAlign: 'center', margin: '4px 0 14px' }}>
          <span className="tag gray">{d.kind === 'revision' ? '서당 · 고친 글' : '서당 답안'}</span>
          <div className="small muted" style={{ marginTop: 6 }}>서당 답안은 등급·상위 %를 매기지 않아요</div>
        </div>
      )}
      <div className="card">
        <div className="small" style={{ color: 'var(--red)', fontWeight: 700 }}>총평</div>
        <div style={{ fontSize: 14 }}>{ev.한줄평.전반}</div>
      </div>
      {guide && <GradeGuide mine={rank.grade} onClose={() => setGuide(false)} />}
    </Screen>
  );
}

function GradeGuide({ mine, onClose }: { mine: string; onClose: () => void }) {
  return (
    <Sheet onClose={onClose}>
      <h3 className="serif" style={{ margin: '0 0 4px' }}>등급 안내</h3>
      <div className="small muted" style={{ marginBottom: 12 }}>같은 회차 응시자 중 내 점수가 어디쯤인지에 따라 6단계 등급이 정해져요.</div>
      <div className="list" style={{ gap: 8 }}>
        {GRADES.map(g => (
          <div key={g} className="card" style={{ display: 'flex', gap: 12, alignItems: 'center', padding: 10, borderColor: g === mine ? 'var(--red)' : undefined, background: g === mine ? '#fbe9e3' : undefined }}>
            <Seal grade={g} />
            <div style={{ flex: 1 }}><b>{g}</b><div className="small muted">{GRADE_INFO[g].range} · {GRADE_INFO[g].desc}</div></div>
            {g === mine && <span className="tag">내 등급</span>}
          </div>
        ))}
      </div>
      <button className="btn dark" style={{ marginTop: 14 }} onClick={onClose}>닫기</button>
    </Sheet>
  );
}

// 근거 인용 칩: 평소엔 18자에서 줄이고, 마우스를 올리면(터치는 탭하면) 원문을 다 보여준다.
const QUOTE_MAX = 18;
function QuoteChip({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  const long = text.length > QUOTE_MAX;
  const shown = open || !long ? text : text.slice(0, QUOTE_MAX) + '…';
  return (
    <span
      className="tag"
      style={{ fontWeight: 500, cursor: long ? 'pointer' : undefined, whiteSpace: 'normal', maxWidth: '100%' }}
      title={long ? text : undefined}
      role={long ? 'button' : undefined}
      tabIndex={long ? 0 : undefined}
      aria-expanded={long ? open : undefined}
      onPointerEnter={e => { if (long && e.pointerType === 'mouse') setOpen(true); }}
      onPointerLeave={e => { if (long && e.pointerType === 'mouse') setOpen(false); }}
      onPointerUp={e => { if (long && e.pointerType !== 'mouse') setOpen(o => !o); }}
      onKeyDown={e => { if (long && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); setOpen(o => !o); } }}
    >“{shown}”</span>
  );
}

export function Detail() {
  const { id } = useParams();
  const nav = useNavigate();
  const { d, err, reload } = useSubmission(id);
  const [tab, setTab] = useState<Area>('표현');
  if (err) return <Screen back title="평가 상세보기"><ErrorBox error={err} onRetry={reload} /></Screen>;
  if (!d) return <Screen back title="평가 상세보기"><Loading /></Screen>;
  const ev = d.eval_json;
  return (
    <Screen back title="평가 상세보기" bottom={<button className="btn light" onClick={() => nav(-1)}>평가 결과로 돌아가기</button>}>
      <div className="tabs">
        {(['표현', '구성', '내용'] as Area[]).map(a => <button key={a} className={`chip ${tab === a ? 'on' : ''}`} onClick={() => setTab(a)}>{a} {ev.영역[a].평균.toFixed(1)}</button>)}
      </div>
      <div className="list">
        {ev.항목.filter(i => i.영역 === tab).map(it => {
          const quotes = it.근거.filter(g => g.인용 && g.인용 !== '…' && g.인용 !== '후보 없음');
          return (
            <div key={it.이름} className="card">
              <div className="row" style={{ alignItems: 'flex-start' }}>
                <div><div className="tag" style={{ background: 'none', padding: 0, color: AREA_COLOR[it.영역] }}>{it.영역}</div><div style={{ fontWeight: 700, fontSize: 16 }}>{it.이름}</div></div>
                <div style={{ flex: 'none', display: 'flex', alignItems: 'center', gap: 6 }}><Dots score={it.score} /><b className="serif" style={{ color: 'var(--red)', fontSize: 18 }}>{scoreLabel(it.score)}</b></div>
              </div>
              <div className="small muted" style={{ marginTop: 4 }}>{RUBRIC[it.이름]?.[it.score] ?? ''}</div>
              {quotes.length > 0 && (
                <>
                  <div className="chips" style={{ margin: '8px 0 6px' }}>{quotes.slice(0, 4).map((g, k) => <QuoteChip key={k} text={g.인용} />)}</div>
                  <ul style={{ margin: 0, paddingLeft: 16, fontSize: 12.5 }}>
                    {it.근거.map((g, k) => <li key={k} style={{ marginBottom: 3 }}>{g.문장 > 0 && <span className="muted">{g.문장}번 문장 · </span>}<b>{g.판정}</b> — {g.이유}</li>)}
                  </ul>
                </>
              )}
              {it.이름 === '분량의 적절성' && <div className="tag" style={{ marginTop: 6 }}>{String(it.글자수 ?? ev.답안.글자수)}자 / {String(it.제시분량 ?? 800)}자</div>}
            </div>
          );
        })}
      </div>
    </Screen>
  );
}

export function Rank() {
  const { id } = useParams();
  const nav = useNavigate();
  const { d } = useSubmission(id);
  if (!d) return <Screen back title="내 위치"><Loading /></Screen>;
  const r = rankingOf(d.eval_json);
  const all = r.parts[3];
  const color = { 표현: 'var(--red)', 구성: 'var(--blue)', 내용: 'var(--yellow)', 전반: 'var(--ink)' };
  return (
    <Screen back title="내 위치" bottom={<button className="btn dark" onClick={() => nav('/others')}>다른 사람 답안 보기 →</button>}>
      <div className="card" style={{ borderColor: 'var(--red)' }}>
        <div className="row" style={{ alignItems: 'center' }}>
          <div><b className="small" style={{ color: 'var(--red)' }}>전반적 평가</b><div className="small muted">세 영역 평균 기준 · 응시자 {r.examinees.toLocaleString()}명</div></div>
          <div style={{ textAlign: 'right' }}><span className="serif" style={{ fontSize: 26, fontWeight: 700 }}>{r.grade}</span> <span className="serif" style={{ color: 'var(--red)', fontSize: 20 }}>{all.top}%</span></div>
        </div>
        <div style={{ borderTop: '1px solid var(--line)', marginTop: 8, paddingTop: 8, fontSize: 13 }}>{all.comment}</div>
      </div>
      <div className="list" style={{ marginTop: 12 }}>
        {r.parts.slice(0, 3).map(p => {
          const g = GRADES.find(x => x === (p.top <= 0.1 ? '장원' : p.top <= 1 ? '아원' : p.top <= 5 ? '탐화' : p.top <= 20 ? '급제자' : p.top <= 50 ? '유생' : '응시생'))!;
          return (
            <div key={p.name} className="card">
              <div className="row" style={{ alignItems: 'center' }}><b><span style={{ color: color[p.name] }}>●</span> {p.name}</b><div style={{ textAlign: 'right' }}><b>상위 {p.top}%</b> <span className="tag">{g}</span></div></div>
              <div className="bar" style={{ margin: '8px 0' }}><i style={{ width: `${100 - p.top}%`, background: color[p.name] }} /></div>
              <div className="small muted">{p.comment}</div>
            </div>
          );
        })}
      </div>
      <div className="small muted" style={{ marginTop: 10 }}>※ 상위 %와 응시자 수는 지금 목업 분포로 계산해요. 실제 서비스에서는 같은 회차 응시자 점수로 계산합니다.</div>
    </Screen>
  );
}
