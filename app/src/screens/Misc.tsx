import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/backend';
import { getConfig, setConfig, type AppConfig, evalModeLabel } from '../api/config';
import type { Source, SubmissionDetail, SubmissionSummary } from '../api/types';
import { aiHealth, gradeOf, gradeOfAvg } from '../api/services';
import { getAuth, logout, otherAnswer, otherAnswers, toggleLike, type OtherAnswer, type OtherCard } from '../api/auth';
import Wongoji from '../components/Wongoji';
import EvaluatingView from '../components/EvaluatingView';
import { Mapae } from '../components/Mapae';
import SeodangSteps from '../components/SeodangSteps';
import { MemoBar, MemoTab, useMemos, ago, type MemoSession } from '../components/Memo';
import { reviseMemoSession } from './reviseMemo';
import { Dialog, ErrorBox, Loading, Screen, Seal, Sheet, useMoreBelow } from '../components/ui';
import { currentWeek, GWAGEO_START_DATE, useNow, weekOf } from '../data/gwageoWeek';
import { clearMemos, handoff, reviseMemoKey } from '../store';
import { useSubmission } from './Result';

// ---------- 글 고치기(서당 수업 후) → 재평가 ----------
export function Revise() {
  const { sid } = useParams();
  const nav = useNavigate();
  const loc = useLocation();
  const [text, setText] = useState<string>((loc.state as { text?: string })?.text ?? '');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [ask, setAsk] = useState(false);
  const [memoSession, setMemoSession] = useState<MemoSession | null>(null);
  const memo = useMemos(reviseMemoKey(sid ?? ''), memoSession);
  // 고칠 글(넘겨받지 않았으면)과 메모봇 세션(그 글의 source·논제)을 위해 처음 답안을 불러온다
  useEffect(() => {
    if (!sid) return;
    api().getSession(sid).then(t => (t.submission_id ? api().getSubmission(t.submission_id) : null)).then(d => {
      if (!d) return;
      setText(cur => cur || d.text);
      setMemoSession(reviseMemoSession(d));
    }).catch(() => {
      // 답안을 못 불러와도(예: 서버가 다시 켜져 세션이 없어짐) 메모봇이 '준비 중'에 멈추지 않게, 이 수업만의 세션으로 시작한다
      setMemoSession(reviseMemoSession({ submission_id: `revise_${sid}`, source: 'seodang', topic: null }));
    });
  }, [sid]);
  const submit = async () => {
    if (!sid) return;
    setAsk(false); setBusy(true); setErr(null);
    try { await api().revision(sid, text); clearMemos(reviseMemoKey(sid)); nav(`/hunjang/${sid}`, { replace: true }); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  if (busy) return <Screen title="서당" sun sub={<SeodangSteps step={4} />}><EvaluatingView kind="revision" /></Screen>;
  return (
    <Screen back title="서당" sun={false} sub={<SeodangSteps step={4} />}
      bottom={<><MemoBar {...memo} /><button className="btn dark" disabled={busy || !text.trim()} onClick={() => setAsk(true)}>고친 글 제출</button></>}>
      <div className="notice" style={{ marginBottom: 10 }}>수업에서 배운 것을 살려 고쳐 보세요. 고친 글은 다시 평가받고, 원래 글과 함께 글 제출 이력에 남아요.</div>
      {err && <ErrorBox error={err} />}
      <Wongoji value={text} onChange={setText} note="수정 중 · 다시 평가받아요" minRows={14} />
      <MemoTab memos={memo.memos} />
      {ask && <Dialog title="고친 글을 낼까요?" body="고친 글은 다시 평가받아요. 이전 평가는 이력에 남아 있어요." ok="제출하기" cancel="취소" onCancel={() => setAsk(false)} onOk={submit} />}
    </Screen>
  );
}

// ---------- 답안 제출 이력 ----------
const AREAS = ['표현', '구성', '내용'] as const;

/** 서당 답안을 원래 글 하나에 고친 글들을 묶는다. 묶음 안은 [원래 글, 고친 글 1, …], 묶음끼리는 최근에 낸 순서. */
function groupSeodang(list: SubmissionSummary[]): SubmissionSummary[][] {
  const byId = new Map(list.map(s => [s.submission_id, s]));
  const rootOf = (s: SubmissionSummary) => {
    const seen = new Set<string>();
    for (let p = s; ; ) { // 고친 글을 또 고친 경우도 맨 처음 글까지 올라간다
      seen.add(p.submission_id);
      const up = p.parent_id ? byId.get(p.parent_id) : undefined;
      if (!up || seen.has(up.submission_id)) return p.submission_id;
      p = up;
    }
  };
  // 목록은 최근 글이 먼저 온다. 뒤집은 뒤 시각으로 정렬해, 시각이 같아도 낸 순서가 지켜지게 한다
  const old = list.filter(s => s.source === 'seodang').reverse().sort((a, b) => Date.parse(a.created_at) - Date.parse(b.created_at));
  const groups = new Map<string, SubmissionSummary[]>();
  for (const s of old) { const r = rootOf(s); const g = groups.get(r) ?? []; groups.delete(r); groups.set(r, [...g, s]); }
  return [...groups.values()].reverse();
}

/** 화면에 보이는 점수(소수 첫째 자리)끼리 비교해 오른 만큼. 안 올랐으면 0 */
// 0.1 단위로 견줘서 오르면 빨강, 내려가면 파랑
const diffColor = (d: number) => (Math.round(d * 10) > 0 ? 'var(--red)' : Math.round(d * 10) < 0 ? 'var(--blue)' : undefined);

export function History() {
  const nav = useNavigate();
  const st = (useLocation().state ?? {}) as { pick?: boolean; tab?: Source };
  const pick = !!st.pick; // 서당에서 '내 답안 수업'으로 들어온 경우: 서당 탭이 먼저 열리고, 과거시험 답안은 고를 수 없다
  const [list, setList] = useState<SubmissionSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<SubmissionSummary | null>(null);
  // 탭은 주소 상태에 둬서, 답안을 보고 뒤로 와도 보던 탭이 그대로다
  const tab: Source = st.tab ?? (pick ? 'seodang' : 'gwageo');
  const blocked = pick && tab === 'gwageo';
  // 서당 탭은 원래 글 하나에 카드 하나(가장 최근 글을 보여 준다)
  const groups = list && tab === 'seodang' ? groupSeodang(list) : null;
  const shown = groups ? groups.map(g => g[g.length - 1]) : blocked ? [] : list?.filter(s => s.source === tab);
  const load = () => { setErr(null); api().listSubmissions(getConfig().studentId).then(setList).catch(e => setErr(e.message)); };
  useEffect(load, []);
  return (
    <Screen tabs={!pick} back={pick} sun={false} title="글 제출 이력">
      {err && <ErrorBox error={err} onRetry={load} />}
      {!list && !err && <Loading />}
      <div className="tabs" role="tablist" style={{ marginBottom: 6 }}>{([['gwageo', '과거시험'], ['seodang', '서당']] as const).map(([k, label]) => <button key={k} role="tab" aria-selected={k === tab} className={`chip ${k === tab ? 'on' : ''}`} onClick={() => nav('/history', { replace: true, state: { pick, tab: k } })}>{label}</button>)}</div>
      {blocked && <div className="notice">서당 답안(고친 글 포함)으로 새 수업을 받을 수 있어요. 과거시험 답안은 고를 수 없어요.</div>}
      {shown && shown.length === 0 && !blocked && <div className="card muted" style={{ textAlign: 'center' }}>아직 낸 답안이 없어요.<br />{tab === 'gwageo' ? '과거시험' : '서당'}에서 글을 써 보세요.</div>}
      <div className="list">
        {shown?.map((s, i) => {
          const group = groups?.[i];
          const first = group && group.length > 1 ? group[0] : null; // 고친 글이 있을 때만 원래 글
          const avg = (s.area_avg.표현 + s.area_avg.구성 + s.area_avg.내용) / 3;
          const g = gradeOf(Math.max(0.1, Math.round(100 * Math.pow(1 - avg / 3, 1.6) * 10) / 10));
          return (
            <button key={s.submission_id} className="card" style={{ textAlign: 'left', display: 'flex', gap: 10, alignItems: 'center' }} onClick={() => (group ? nav(`/history/seodang/${group[0].submission_id}`, { state: { fromHistory: true } }) : setSel(s))}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="small" style={{ fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.source === 'gwageo' ? `제${weekOf(s.created_at)}회 과거시험` : '서당'}{s.kind === 'revision' && !first ? ' · 고친 글' : ''}{s.input_method === 'ocr' ? ' · 촬영' : ''} · {s.topic_text}
                </div>
                <div style={{ background: '#fffdf8', borderRadius: 8, padding: '6px 10px', margin: '6px 0', color: 'var(--ink2)', fontSize: 13, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.text_preview} …</div>
                {group && first && <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 6 }}>
                  <span className="tag" style={{ background: 'var(--ink)', color: '#fff' }}>고친 글 {group.length - 1}편</span>
                  <span className="small muted">마지막 수정 {ago(s.created_at)}</span>
                </div>}
                <div className="chips" style={{ gap: 4 }}>
                  {AREAS.map(a => <span key={a} className="tag" style={{ fontWeight: 500, display: 'inline-flex', alignItems: 'center', gap: 4 }}>{a} <Mapae score={s.area_avg[a]} size={16} /></span>)}
                  {!first && <span className="small muted" style={{ marginLeft: 4 }}>{ago(s.created_at)}</span>}
                </div>
              </div>
              {s.source === 'gwageo' && <div style={{ flex: 'none', textAlign: 'center' }}><Seal grade={g} /><div className="small" style={{ fontWeight: 600 }}>{g}</div></div>}
            </button>
          );
        })}
      </div>
      {sel && (
        <Sheet onClose={() => setSel(null)}>
          <div className="small muted">제{weekOf(sel.created_at)}회 과거시험</div>
          <h3 className="serif" style={{ margin: '4px 0 14px', fontSize: 17 }}>{sel.topic_text}</h3>
          <div className="list">
            <button className="btn dark" onClick={() => nav(`/result/${sel.submission_id}`, { state: { fromHistory: true } })}>평가 보기</button>
            <button className="btn light" onClick={() => nav(`/answer/${sel.submission_id}`)}>제출한 답안 보기</button>
            <div className="small muted" style={{ textAlign: 'center' }}>과거시험 답안은 공정한 경쟁을 위해 서당에 가져갈 수 없어요.</div>
          </div>
        </Sheet>
      )}
    </Screen>
  );
}

// ---------- 서당 답안: 원래 글·고친 글 비교 ----------
/** 문장(. ? ! 와 줄바꿈 기준)으로 나눈다. 이어 붙이면 원문 그대로다. */
const splitText = (t: string) => t.match(/[^.?!\n]+[.?!]*|[.?!]+|\n/g) ?? [];

/** 원래 글에 없던 문장만 초록으로 칠한 글. origin이 없으면(원래 글) 칠하지 않는다. */
function MarkedText({ text, origin }: { text: string; origin?: string }) {
  if (origin === undefined) return <>{text}</>;
  const had = new Set(splitText(origin).map(x => x.trim()));
  return <>{splitText(text).map((part, i) => {
    const s = part.trim();
    if (!s || had.has(s)) return part;
    const at = part.indexOf(s);
    return <span key={i}>{part.slice(0, at)}<mark style={{ background: '#e1ecdc', color: 'inherit', borderRadius: 4, padding: '2px 0', boxDecorationBreak: 'clone', WebkitBoxDecorationBreak: 'clone' }}>{s}</mark>{part.slice(at + s.length)}</span>;
  })}</>;
}

export function SeodangCompare() {
  const { rootId } = useParams();
  const nav = useNavigate();
  // 보던 글은 주소 상태에 둬서, 평가를 보고 뒤로 와도 그 글이 그대로 선택돼 있다
  const st = (useLocation().state ?? {}) as { fromHistory?: boolean; id?: string };
  const [texts, setTexts] = useState<SubmissionSummary[] | null>(null);
  const [details, setDetails] = useState<SubmissionDetail[]>([]);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [showTopic, setShowTopic] = useState(false);
  // 원문 칸: 글이 길면 칸 안에서만 스크롤(아래 버튼이 밀려 내려가지 않게). 보는 글이 바뀌면 다시 잰다
  const [textRef, more] = useMoreBelow<HTMLDivElement>([texts, st.id]);
  const load = () => {
    setErr(null);
    (async () => {
      const group = groupSeodang(await api().listSubmissions(getConfig().studentId)).find(g => g[0].submission_id === rootId);
      if (!group) throw new Error('답안을 찾을 수 없습니다.');
      setDetails(await Promise.all(group.map(s => api().getSubmission(s.submission_id))));
      setTexts(group);
    })().catch(e => setErr((e as Error).message));
  };
  useEffect(load, [rootId]);
  const back = () => (st.fromHistory ? nav(-1) : nav('/history', { replace: true, state: { tab: 'seodang' } }));
  const toSeodang = async (s: SubmissionSummary) => {
    setBusy(true); setErr(null);
    try { const t = await api().startSession(s.submission_id); handoff.turn = t; nav(`/hunjang/${t.session_id}`); }
    catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!texts) return <Screen back onBack={back} sun={false} title="글 제출 이력">{err ? <ErrorBox error={err} onRetry={load} /> : <Loading />}</Screen>;
  const last = texts.length - 1;
  const found = texts.findIndex(s => s.submission_id === st.id);
  const cur = found < 0 ? last : found; // 처음 들어오면 마지막 글
  const sel = texts[cur];
  // 보여 주는 순서: 최초 · 최종(고정) → 중간 고침 1, 2, …
  const name = (i: number) => (i === 0 ? '최초' : i === last ? '최종' : `고침 ${i}`);
  const order = last > 0 ? [0, last, ...texts.slice(1, last).map((_, k) => k + 1)] : [0];
  const pinned = order.slice(0, 2), middle = order.slice(2);
  const cell = { padding: '7px 8px', textAlign: 'center', whiteSpace: 'nowrap', minWidth: 58 } as const;
  // 표에서 왼쪽 칸(영역 이름) + 최초 + 최종은 가로로 밀어도 고정
  const LABEL_W = 44, COL_W = 58;
  const stick = (k: number) => k < pinned.length + 1 ? { position: 'sticky', left: k === 0 ? 0 : LABEL_W + (k - 1) * COL_W, zIndex: 1, background: 'var(--card)', width: k === 0 ? LABEL_W : COL_W, minWidth: k === 0 ? LABEL_W : COL_W, maxWidth: k === 0 ? LABEL_W : COL_W, boxShadow: k === pinned.length && middle.length ? 'inset -1px 0 0 var(--line)' : undefined } as const : {};
  const tab = (i: number) => <button key={texts[i].submission_id} role="tab" aria-selected={i === cur} className={`chip ${i === cur ? 'on' : ''}`} style={{ flex: 'none' }} onClick={() => nav(`/history/seodang/${rootId}`, { replace: true, state: { ...st, id: texts[i].submission_id } })}>{name(i)}</button>;
  return (
    <Screen back onBack={back} sun={false} title="글 제출 이력" fill
      bottom={<>
        <button className="btn dark" onClick={() => nav(`/result/${sel.submission_id}`)}>이 글의 평가 보기</button>
        {sel.can_take_to_seodang && <button className="btn red" disabled={busy} onClick={() => toSeodang(sel)}>{busy ? '훈장님을 모시는 중…' : '이 글로 서당 다시 가기'}</button>}
      </>}>
      <button className="card" style={{ width: '100%', padding: '10px 14px', display: 'flex', alignItems: 'center', gap: 8, textAlign: 'left' }} onClick={() => setShowTopic(true)}>
        <span className="tag" style={{ flex: 'none' }}>논제</span>
        <span className="serif small" style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{sel.topic_text}</span>
      </button>
      <div className="card" style={{ padding: '8px 10px', overflowX: 'auto' }}>
        <table style={{ width: '100%', borderCollapse: 'collapse', fontSize: 14 }}>
          <thead><tr><td style={stick(0)} />{order.map((i, k) => <th key={texts[i].submission_id} scope="col" className="small muted" style={{ ...cell, fontWeight: 400, ...stick(k + 1) }}>{name(i)}</th>)}</tr></thead>
          <tbody>{AREAS.map(a => (
            <tr key={a}>
              {/* 최초보다 최종이 오른 영역은 빨강, 내려간 영역은 파랑(재평가 결과와 같게). 칸에는 마패만 */}
              <th scope="row" style={{ ...cell, textAlign: 'left', ...stick(0), color: diffColor(texts[last].area_avg[a] - texts[0].area_avg[a]) }}>{a}</th>
              {order.map((i, k) => { const s = texts[i]; return <td key={s.submission_id} style={{ ...cell, verticalAlign: 'middle', ...stick(k + 1) }}><span style={{ display: 'inline-flex' }}><Mapae score={s.area_avg[a]} size={i === last ? 28 : 24} /></span></td>; })}
            </tr>
          ))}</tbody>
        </table>
      </div>
      {/* 최초·최종 탭은 고정, 중간 고침 탭만 가로로 넘김 */}
      <div role="tablist" style={{ display: 'flex', gap: 6, alignItems: 'flex-start' }}>
        <div className="tabs" style={{ flex: 'none', overflow: 'visible' }}>{pinned.map(tab)}</div>
        {middle.length > 0 && <div className="tabs" style={{ flex: 1, minWidth: 0, borderLeft: '1px solid var(--line)', paddingLeft: 6 }}>{middle.map(tab)}</div>}
      </div>
      <div className="textbox">
        <div key={sel.submission_id} ref={textRef} className={`serif textbox-scroll${more ? ' more' : ''}`}>
          <MarkedText text={details[cur].text} origin={cur > 0 ? details[0].text : undefined} />
        </div>
        {more && <span className="textbox-more">아래로 더 있어요 ↓</span>}
      </div>
      {err && <ErrorBox error={err} />}
      {showTopic && <Sheet onClose={() => setShowTopic(false)}><div className="small muted">논제</div><div className="serif" style={{ fontSize: 16, fontWeight: 600, margin: '6px 0 16px', whiteSpace: 'pre-line' }}>{sel.topic_text}</div><button className="btn light sm" onClick={() => setShowTopic(false)}>닫기</button></Sheet>}
    </Screen>
  );
}

export function AnswerView() {
  const { id } = useParams();
  const { d, err } = useSubmission(id);
  if (err) return <Screen back title="제출한 답안"><ErrorBox error={err} /></Screen>;
  if (!d) return <Screen back title="제출한 답안"><Loading /></Screen>;
  return (
    <Screen back title="제출한 답안" right={<span className="pillbtn">읽기 전용</span>} sun={false}>
      <div className="card" style={{ padding: '10px 14px', marginBottom: 10, display: 'flex', gap: 8 }}><b style={{ color: 'var(--red)', flex: 'none' }} className="small">논제</b><span className="serif small">{d.topic_text}</span></div>
      <Wongoji value={d.text} readOnly note={`제출 완료 · ${new Date(d.created_at).toLocaleString('ko-KR')}`} minRows={10} />
    </Screen>
  );
}

// ---------- 다른 사람의 답안(과거시험, 마감된 회차만) ----------
export function Others() {
  const nav = useNavigate();
  const now = useNow();
  // Rank에서 넘어오면 그 회차, 아니면 마감된 가장 최근 회차
  const st = (useLocation().state ?? {}) as { week?: number };
  const week = st.week ?? currentWeek(now) - 1;
  const [data, setData] = useState<{ closed: boolean; answers: OtherCard[] } | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const server = getConfig().mode === 'server';
  const load = () => { setErr(null); if (server && week >= 1) otherAnswers(week).then(setData).catch(e => setErr(e.message)); };
  useEffect(load, [week]);
  const opensAt = new Date(Date.parse(GWAGEO_START_DATE) + week * 7 * 86400000 - 1).toLocaleDateString('ko-KR', { month: 'long', day: 'numeric', weekday: 'short' });
  return (
    <Screen tabs={!st.week} back={!!st.week} title="다른 사람의 답안">
      {!server ? <div className="notice">다른 사람의 답안은 [설정]에서 훈장님 서버 모드로 바꾸면 볼 수 있어요.</div>
        : week < 1 ? <div className="card muted" style={{ textAlign: 'center' }}>제1회 과거시험이 마감되면 다른 사람의 답안이 공개돼요.</div>
        : <>
          <div className="small muted" style={{ marginBottom: 8 }}>제{week}회 과거시험</div>
          {err && <ErrorBox error={err} onRetry={load} />}
          {!data && !err && <Loading />}
          {data && !data.closed && <div className="card muted" style={{ textAlign: 'center' }}>제{week}회 답안은 {opensAt} 마감 뒤에 공개돼요.</div>}
          {data?.closed && data.answers.length === 0 && <div className="card muted" style={{ textAlign: 'center' }}>이 회차에 공개된 답안이 없어요.</div>}
          <div className="list">
            {data?.closed && data.answers.map(s => { const g = gradeOfAvg(s.avg); return (
              <button key={s.submission_id} className="card" style={{ display: 'flex', gap: 10, alignItems: 'center', textAlign: 'left' }} onClick={() => nav(`/others/${s.submission_id}`)}>
                <div style={{ flex: 1, minWidth: 0 }}>
                  <b className="small">{s.display_name}</b>{s.mine && <span className="tag" style={{ marginLeft: 6 }}>내 글</span>}
                  <div style={{ background: '#fffdf8', borderRadius: 8, padding: '6px 10px', margin: '6px 0', color: 'var(--ink2)', fontSize: 13, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.text_preview} …</div>
                  <span className="tag" style={s.liked ? { color: 'var(--red)' } : undefined}>♥ 추천 {s.likes}</span>
                </div>
                <div style={{ flex: 'none', textAlign: 'center' }}><Seal grade={g} /><div className="small">{g}</div></div>
              </button>); })}
          </div>
        </>}
    </Screen>
  );
}

export function OtherAnswerView() {
  const nav = useNavigate();
  const { id } = useParams();
  const [d, setD] = useState<OtherAnswer | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useEffect(() => { if (id) otherAnswer(id).then(setD).catch(e => setErr(e.message)); }, [id]);
  const like = async () => {
    if (!d || busy) return;
    setBusy(true); setErr(null);
    try { const r = await toggleLike(d.submission_id); setD({ ...d, ...r }); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
  };
  if (!d) return <Screen back title="다른 사람의 답안">{err ? <ErrorBox error={err} /> : <Loading />}</Screen>;
  return (
    <Screen back title={`${d.display_name}의 답안`} sun={false}
      bottom={d.mine ? undefined : !getAuth() ? <button className="btn light" onClick={() => nav('/login')}>♥ 로그인하면 추천할 수 있어요 · {d.likes}</button>
        : <button className={`btn ${d.liked ? 'red' : 'light'}`} disabled={busy} onClick={like}>♥ {d.liked ? '추천함' : '추천하기'} · {d.likes}</button>}>
      <div className="card" style={{ padding: '10px 14px', marginBottom: 10, display: 'flex', gap: 8 }}><b style={{ color: 'var(--red)', flex: 'none' }} className="small">논제</b><span className="serif small">{d.topic_text}</span></div>
      <div className="chips" style={{ gap: 4, marginBottom: 10 }}>
        {AREAS.map(a => <span key={a} className="tag" style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>{a} <Mapae score={d.area_avg[a]} size={16} /></span>)}
      </div>
      {d.comments.전반 && <div className="card small" style={{ marginBottom: 10 }}>{d.comments.전반}</div>}
      <Wongoji value={d.text} readOnly note={`제${d.week}회 과거시험 · 읽기 전용`} minRows={10} />
      {err && <ErrorBox error={err} />}
    </Screen>
  );
}

// ---------- 설정 ----------
export function Settings() {
  const nav = useNavigate();
  const [c, setC] = useState<AppConfig>(getConfig());
  const [health, setHealth] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<string | null>(null);
  const [reset, setReset] = useState(false);
  const upd = (p: Partial<AppConfig>) => { setConfig(p); setC(getConfig()); }; // 바꾼 칸만 저장(손님 ID가 기기 설정에 남지 않게)
  const check = async () => {
    setHealth('확인 중…');
    try {
      const r = await fetch(c.serverUrl.replace(/\/+$/, '') + '/version');
      const v = await r.json();
      setHealth(`연결됨 · ${v.hunjang_version ?? ''} · ${v.llm_backend ?? ''} ${v.model ?? ''}`);
    } catch { setHealth('연결 실패 · 주소와 서버가 켜져 있는지 확인하세요'); }
  };
  const checkAi = async () => {
    setAiStatus('확인 중…');
    try {
      const h = await aiHealth();
      const name: Record<string, string> = { qg: '문제생성', memo: '메모봇', ocr: 'OCR' };
      setAiStatus(`연결됨 · ${Object.entries(h.models).map(([k, m]) => `${name[k] ?? k} ${m.loaded ? '✓' : '✗'}`).join(' · ')}`);
    } catch { setAiStatus('연결 실패 · 주소와 AI 서버가 켜져 있는지 확인하세요'); }
  };
  const field = { width: '100%', border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px', background: '#fffdf8', marginTop: 4 } as const;
  return (
    <Screen tabs title="설정">
      <div className="card list">
        <div>
          <b>연결 방식</b>
          <div className="chips" style={{ marginTop: 6 }}>
            <button className={`chip ${c.mode === 'local' ? 'on' : ''}`} onClick={() => upd({ mode: 'local' })}>휴대폰 목업</button>
            <button className={`chip ${c.mode === 'server' ? 'on' : ''}`} onClick={() => upd({ mode: 'server' })}>훈장님 서버</button>
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>목업: 서버 없이 정해진 대본으로 흐름을 끝까지 볼 수 있어요. 서버: 시연용 서버(훈장님 에이전트 FastAPI)를 불러요.</div>
        </div>
        <label>서버 주소<input style={field} value={c.serverUrl} onChange={e => upd({ serverUrl: e.target.value.trim() })} placeholder="http://210.94.172.166:8000" /></label>
        <div className="small muted">기본은 4090 서버의 훈장님(학습한 LoRA)이에요. 에뮬레이터에서 이 PC의 서버는 http://10.0.2.2:8000, 같은 와이파이의 PC는 그 PC의 IP 주소를 넣으세요.</div>
        <button className="btn light sm" onClick={check}>서버 연결 확인</button>
        {health && <div className="small">{health}</div>}
        <label>AI 서버 주소<input style={field} value={c.aiServerUrl} onChange={e => upd({ aiServerUrl: e.target.value.trim() })} placeholder="http://210.94.172.166:8001" /></label>
        <div className="small muted">문제생성·메모봇·OCR을 부르는 서버예요. 서버 모드에서만 써요.</div>
        <button className="btn light sm" onClick={checkAi}>AI 서버 연결 확인</button>
        {aiStatus && <div className="small">{aiStatus}</div>}
      </div>
      {c.mode === 'server' && <div className="card list" style={{ marginTop: 12 }}>
        <div className="row" style={{ alignItems: 'center' }}>
          <div><b>계정</b><div className="small muted">{getAuth() ? `${getAuth()!.display_name} (${getAuth()!.username})` : '손님으로 쓰는 중 · 앱을 끄면 기록이 사라져요'}</div></div>
          {getAuth() ? <button className="btn light sm" style={{ width: 'auto' }} onClick={() => { logout(); setC(getConfig()); nav('/'); }}>로그아웃</button>
            : <button className="btn dark sm" style={{ width: 'auto' }} onClick={() => nav('/login')}>로그인·가입</button>}
        </div>
      </div>}
      <div className="card list" style={{ marginTop: 12 }}>
        <label>이름(훈장님이 부르는 이름)<input style={field} value={c.studentName} onChange={e => upd({ studentName: e.target.value })} /></label>
        <label>학생 ID<input style={field} value={c.studentId} onChange={e => upd({ studentId: e.target.value.trim() })} /></label>
        <div>
          <b>목업 평가 방식</b>
          <div className="chips" style={{ marginTop: 6 }}>
            <button className={`chip ${c.mockScenario === 'many' ? 'on' : ''}`} onClick={() => upd({ mockScenario: 'many' })}>수업 여러 개(시연용)</button>
            <button className={`chip ${c.mockScenario === 'example' ? 'on' : ''}`} onClick={() => upd({ mockScenario: 'example' })}>평가 JSON 예시 그대로</button>
          </div>
          <div className="small muted" style={{ marginTop: 6 }}>시연용은 '글 구조의 완결성'을 1점으로 두어 구성 스승 도식 수업까지 열려요. 휴대폰 목업 모드에서만 적용돼요.</div>
        </div>
        <button className="btn light sm" onClick={() => setReset(true)}>휴대폰에 저장된 목업 기록 지우기</button>
      </div>
      <div className="small muted" style={{ marginTop: 12, textAlign: 'center' }}>조선논술대전 앱 0.1 · {evalModeLabel(c.mode)}</div>
      {reset && <Dialog title="기록을 지울까요?" body="휴대폰 목업 모드의 답안 이력·수업·메모·임시저장이 모두 지워져요. 서버 기록은 그대로예요." ok="지우기" cancel="취소" onCancel={() => setReset(false)}
        onOk={() => { Object.keys(localStorage).filter(k => k.startsWith('josun.') && k !== 'josun.config.v1').forEach(k => localStorage.removeItem(k)); setReset(false); }} />}
    </Screen>
  );
}
