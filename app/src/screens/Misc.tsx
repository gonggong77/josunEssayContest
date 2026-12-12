import { useEffect, useState } from 'react';
import { useLocation, useNavigate, useParams } from 'react-router-dom';
import { api } from '../api/backend';
import { getConfig, setConfig, type AppConfig } from '../api/config';
import type { Source, SubmissionSummary } from '../api/types';
import { aiHealth, gradeOf, GRADE_INFO } from '../api/services';
import Wongoji from '../components/Wongoji';
import { MemoBar, MemoTab, useMemos, ago } from '../components/Memo';
import { Dialog, ErrorBox, Loading, Screen, Seal, Sheet } from '../components/ui';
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
  const memo = useMemos(reviseMemoKey(sid ?? ''));
  useEffect(() => {
    if (text || !sid) return;
    api().getSession(sid).then(t => (t.submission_id ? api().getSubmission(t.submission_id) : null)).then(d => { if (d) setText(d.text); }).catch(() => {});
  }, [sid]); // eslint-disable-line
  const submit = async () => {
    if (!sid) return;
    setAsk(false); setBusy(true); setErr(null);
    try { await api().revision(sid, text); clearMemos(reviseMemoKey(sid)); nav(`/hunjang/${sid}`, { replace: true }); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  return (
    <Screen back title="서당 · 글 고치기" sun={false}
      bottom={<><MemoBar {...memo} /><button className="btn dark" disabled={busy || !text.trim()} onClick={() => setAsk(true)}>{busy ? '다시 평가하는 중…' : '고친 글 제출'}</button></>}>
      <div className="notice" style={{ marginBottom: 10 }}>수업에서 배운 것을 살려 고쳐 보세요. 고친 글은 다시 평가받고, 원래 글과 함께 답안 제출 이력에 남아요.</div>
      {err && <ErrorBox error={err} />}
      <Wongoji value={text} onChange={setText} note="수정 중 · 다시 평가받아요" minRows={14} />
      <MemoTab memos={memo.memos} />
      {ask && <Dialog title="고친 글을 낼까요?" body="고친 글은 다시 평가받아요. 이전 평가는 이력에 남아 있어요." ok="제출하기" cancel="취소" onCancel={() => setAsk(false)} onOk={submit} />}
    </Screen>
  );
}

// ---------- 답안 제출 이력 ----------
export function History() {
  const nav = useNavigate();
  const st = (useLocation().state ?? {}) as { pick?: boolean; tab?: Source };
  const pick = !!st.pick; // 서당에서 '내 답안으로 수업 받기'로 들어온 경우
  const [list, setList] = useState<SubmissionSummary[] | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [sel, setSel] = useState<SubmissionSummary | null>(null);
  const [busy, setBusy] = useState(false);
  // 탭은 주소 상태에 둬서, 답안을 보고 뒤로 와도 보던 탭이 그대로다
  const tab: Source = pick ? 'seodang' : st.tab ?? 'gwageo';
  const shown = list?.filter(s => s.source === tab && (!pick || s.can_take_to_seodang));
  const load = () => { setErr(null); api().listSubmissions(getConfig().studentId).then(setList).catch(e => setErr(e.message)); };
  useEffect(load, []);
  const toSeodang = async (s: SubmissionSummary) => {
    setBusy(true);
    try { const t = await api().startSession(s.submission_id); handoff.turn = t; nav(`/hunjang/${t.session_id}`); }
    catch (e) { setErr((e as Error).message); setSel(null); } finally { setBusy(false); }
  };
  return (
    <Screen menu={!pick} back={pick} sun={false} title={pick ? '수업 받을 답안 고르기' : '답안 제출 이력'}>
      {pick && <div className="notice" style={{ marginBottom: 10 }}>서당 답안(고친 글 포함)으로 새 수업을 받을 수 있어요. 과거시험 답안은 고를 수 없어요.</div>}
      {err && <ErrorBox error={err} onRetry={load} />}
      {!list && !err && <Loading />}
      {!pick && <div className="tabs" role="tablist" style={{ marginBottom: 6 }}>{([['gwageo', '과거시험'], ['seodang', '서당']] as const).map(([k, label]) => <button key={k} role="tab" aria-selected={k === tab} className={`chip ${k === tab ? 'on' : ''}`} onClick={() => nav('/history', { replace: true, state: { tab: k } })}>{label}</button>)}</div>}
      {shown && shown.length === 0 && <div className="card muted" style={{ textAlign: 'center' }}>아직 낸 답안이 없어요.<br />{tab === 'gwageo' ? '과거시험' : '서당'}에서 글을 써 보세요.</div>}
      <div className="list">
        {shown?.map(s => {
          const avg = (s.area_avg.표현 + s.area_avg.구성 + s.area_avg.내용) / 3;
          const g = gradeOf(Math.max(0.1, Math.round(100 * Math.pow(1 - avg / 3, 1.6) * 10) / 10));
          const parent = s.parent_id ? list?.find(x => x.submission_id === s.parent_id) : null;
          return (
            <button key={s.submission_id} className="card" style={{ textAlign: 'left', display: 'flex', gap: 10, alignItems: 'center' }} onClick={() => (pick ? toSeodang(s) : setSel(s))} disabled={busy}>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="small" style={{ fontWeight: 700, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                  {s.source === 'gwageo' ? '과거시험' : '서당'}{s.kind === 'revision' ? ' · 고친 글' : ''}{s.input_method === 'ocr' ? ' · 촬영' : ''} · {s.topic_text}
                </div>
                <div style={{ background: '#fffdf8', borderRadius: 8, padding: '6px 10px', margin: '6px 0', color: 'var(--ink2)', fontSize: 13, whiteSpace: 'nowrap', overflow: 'hidden', textOverflow: 'ellipsis' }}>{s.text_preview} …</div>
                <div className="chips" style={{ gap: 4 }}>
                  {(['표현', '구성', '내용'] as const).map(a => <span key={a} className="tag" style={{ fontWeight: 500 }}>{a} {s.area_avg[a].toFixed(1)}</span>)}
                  <span className="small muted" style={{ marginLeft: 4 }}>{ago(s.created_at)}</span>
                </div>
                {parent && <div className="small muted" style={{ marginTop: 4 }}>↳ 원래 글 {ago(parent.created_at)} 제출본을 고친 글</div>}
              </div>
              <div style={{ flex: 'none', textAlign: 'center' }}>
                {s.source === 'gwageo' ? <><Seal grade={g} /><div className="small" style={{ fontWeight: 600 }}>{g}</div></> : <span className="tag gray">서당</span>}
              </div>
            </button>
          );
        })}
      </div>
      {sel && (
        <Sheet onClose={() => setSel(null)}>
          <div className="small muted">{sel.source === 'gwageo' ? '과거시험' : '서당'}{sel.kind === 'revision' ? ' · 고친 글' : ''}</div>
          <h3 className="serif" style={{ margin: '4px 0 14px', fontSize: 17 }}>{sel.topic_text}</h3>
          <div className="list">
            <button className="btn dark" onClick={() => nav(`/result/${sel.submission_id}`)}>평가 보기</button>
            <button className="btn light" onClick={() => nav(`/answer/${sel.submission_id}`)}>제출한 답안 보기</button>
            {sel.can_take_to_seodang
              ? <button className="btn red" disabled={busy} onClick={() => toSeodang(sel)}>{busy ? '훈장님을 모시는 중…' : '이 답안 들고 서당 가기'}</button>
              : <div className="small muted" style={{ textAlign: 'center' }}>과거시험 답안은 공정한 경쟁을 위해 서당에 가져갈 수 없어요.</div>}
          </div>
        </Sheet>
      )}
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

// ---------- 다른 사람 글 보기 (MVP 이후) ----------
export function Others() {
  const sample = [
    { n: '붓끝의 선비', p: 'AI가 그린 그림에 붓을 쥔 손은 …', top: 0.1, like: 48 },
    { n: '달빛 서생', p: '창작의 본질이 의도라면 …', top: 2.1, like: 31 },
    { n: '새벽 학자', p: '저작권은 사람을 지키는 …', top: 12.4, like: 27 },
  ];
  return (
    <Screen back title="다른 사람의 답안">
      <div className="notice" style={{ marginBottom: 12 }}>MVP 이후 기능이에요. 지금은 화면 예시만 보여 줘요.</div>
      <div className="list">
        {sample.map(s => { const g = gradeOf(s.top); return (
          <div key={s.n} className="card" style={{ display: 'flex', gap: 10, alignItems: 'center' }}>
            <div style={{ flex: 1 }}><b className="small">{s.n}</b><div style={{ background: '#fffdf8', borderRadius: 8, padding: '6px 10px', margin: '6px 0', color: 'var(--ink2)', fontSize: 13 }}>{s.p}</div><span className="tag">♥ 추천 {s.like}</span> <span className="tag">상위 {s.top}%</span></div>
            <div style={{ flex: 'none', textAlign: 'center' }}><Seal grade={g} /><div className="small">{g}</div><div className="small muted">{GRADE_INFO[g].seal}</div></div>
          </div>); })}
      </div>
    </Screen>
  );
}

// ---------- 설정 ----------
export function Settings() {
  const [c, setC] = useState<AppConfig>(getConfig());
  const [health, setHealth] = useState<string | null>(null);
  const [aiStatus, setAiStatus] = useState<string | null>(null);
  const [reset, setReset] = useState(false);
  const upd = (p: Partial<AppConfig>) => { const n = { ...c, ...p }; setC(n); setConfig(n); };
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
    <Screen menu title="설정">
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
      <div className="small muted" style={{ marginTop: 12, textAlign: 'center' }}>조선논술대전 앱 0.1 · 평가 LLM 연결 전(목업 평가)</div>
      {reset && <Dialog title="기록을 지울까요?" body="휴대폰 목업 모드의 답안 이력·수업·메모·임시저장이 모두 지워져요. 서버 기록은 그대로예요." ok="지우기" cancel="취소" onCancel={() => setReset(false)}
        onOk={() => { Object.keys(localStorage).filter(k => k.startsWith('josun.') && k !== 'josun.config.v1').forEach(k => localStorage.removeItem(k)); setReset(false); }} />}
    </Screen>
  );
}
