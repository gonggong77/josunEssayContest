// 로그인·가입(서버 모드에서만, 선택). 성공하면 과거시험 화면으로 간다. 손님으로 쓰던 기록은 넘어가지 않는다.
import { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { login, signup } from '../api/auth';
import { ErrorBox, Screen } from '../components/ui';

export default function Login() {
  const nav = useNavigate();
  const [join, setJoin] = useState(false);
  const [id, setId] = useState('');
  const [pw, setPw] = useState('');
  const [name, setName] = useState('');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const go = async () => {
    setBusy(true); setErr(null);
    try { await (join ? signup(id.trim(), pw, name.trim()) : login(id.trim(), pw)); nav('/', { replace: true }); }
    catch (e) { setErr((e as Error).message); setBusy(false); }
  };
  const field = { width: '100%', border: '1px solid var(--line)', borderRadius: 10, padding: '10px 12px', background: '#fffdf8', marginTop: 4 } as const;
  const ok = id.trim() && pw && (!join || name.trim());
  return (
    <Screen back title={join ? '가입하기' : '로그인'}>
      <form className="card list" onSubmit={e => { e.preventDefault(); if (ok && !busy) go(); }}>
        <label>아이디<input style={field} value={id} onChange={e => setId(e.target.value)} autoCapitalize="none" autoComplete="username" /></label>
        <label>비밀번호<input style={field} type="password" value={pw} onChange={e => setPw(e.target.value)} autoComplete={join ? 'new-password' : 'current-password'} /></label>
        {join && <label>이름(다른 사람에게 보이는 이름)<input style={field} value={name} onChange={e => setName(e.target.value)} maxLength={10} /></label>}
        <div className="small muted">로그인하면 내 기록이 남고 다른 사람의 답안에 추천할 수 있어요. 손님으로 쓰던 기록은 옮겨지지 않아요.</div>
        {join && <div className="small muted">과거시험 답안은 그 회차가 마감된 뒤 이 이름과 함께 다른 응시자에게 공개돼요.</div>}
        {err && <ErrorBox error={err} />}
        <button className="btn dark" type="submit" disabled={!ok || busy}>{busy ? '잠시만요…' : join ? '가입하기' : '로그인'}</button>
        <button className="btn light sm" type="button" onClick={() => { setJoin(!join); setErr(null); }}>{join ? '이미 계정이 있어요 · 로그인' : '처음이에요 · 가입하기'}</button>
      </form>
    </Screen>
  );
}
