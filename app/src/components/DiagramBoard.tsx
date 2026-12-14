// 구성 스승(이이 선생) 도식 수업 화면. 조작은 모두 lessonAction(op)으로 보내고(서버 또는 로컬 목업), 돌아온 view를 그린다.
import { useLayoutEffect, useRef, useState } from 'react';
import { api } from '../api/backend';
import type { ActionResponse, DiagramOp, DiagramView, Piece, Shape } from '../api/types';
import { Sheet } from './ui';
import Face from './Face';

const LABEL: Record<Shape, string> = { terminal: '단말(문제·결론)', rect: '사각형 · 주장', parallelogram: '평행사변형 · 근거', hexagon: '육각형 · 전제', diamond: '마름모 · 반론' };
const STYLE: Record<Shape, { bg: string; fg: string; clip?: string; radius?: number }> = {
  terminal: { bg: '#3b3330', fg: '#fff', radius: 999 },
  rect: { bg: '#dfe5f1', fg: '#22355c', radius: 6 },
  parallelogram: { bg: '#e1ecdc', fg: '#2f4a2b', clip: 'polygon(10% 0, 100% 0, 90% 100%, 0 100%)' },
  hexagon: { bg: '#fbe8c9', fg: '#6b4510', clip: 'polygon(9% 0, 91% 0, 100% 50%, 91% 100%, 9% 100%, 0 50%)' },
  diamond: { bg: '#f6dcd4', fg: '#7d2a1c', clip: 'polygon(50% 0, 100% 50%, 50% 100%, 0 50%)' },
};

function PieceBox({ p, selected, from, onTap, refCb }: { p: Piece; selected: boolean; from: boolean; onTap: () => void; refCb: (el: HTMLDivElement | null) => void }) {
  const s = STYLE[p.shape];
  const ring = from ? 'var(--red)' : selected ? '#221e1c' : 'transparent';
  return (
    <div ref={refCb} onClick={onTap} style={{ filter: `drop-shadow(0 0 0 ${ring}) drop-shadow(0 0 2px ${ring}) drop-shadow(0 0 1px ${ring})`, cursor: 'pointer' }}>
      <div style={{ background: s.bg, color: s.fg, clipPath: s.clip, borderRadius: s.radius, minHeight: p.shape === 'diamond' ? 70 : 54, padding: p.shape === 'diamond' ? '14px 26px' : p.shape === 'terminal' ? '8px 14px' : '8px 16px', display: 'grid', placeItems: 'center', textAlign: 'center', fontSize: 11.5, lineHeight: 1.35, border: p.text ? undefined : '1.5px dashed rgba(0,0,0,.25)' }}>
        {p.text ?? <span style={{ opacity: .6 }}>{p.shape_locked ? '빈 도형 · 글귀를 넣으세요' : '글귀 없음'}</span>}
      </div>
    </div>
  );
}

export default function DiagramBoard({ lessonId, initial, onEnded, onClose }: {
  lessonId: string; initial?: DiagramView; onEnded: (r: ActionResponse) => void; onClose: () => void;
}) {
  const [view, setView] = useState<DiagramView | null>(initial ?? null);
  const [sel, setSel] = useState<string | null>(null);
  const [from, setFrom] = useState<string | null>(null);
  const [opts, setOpts] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const [ending, setEnding] = useState<ActionResponse | null>(null);
  const [attempts, setAttempts] = useState(0);
  const refs = useRef<Record<string, HTMLDivElement | null>>({});
  const box = useRef<HTMLDivElement>(null);
  const [lines, setLines] = useState<{ x1: number; y1: number; x2: number; y2: number; locked: boolean; key: string }[]>([]);

  useLayoutEffect(() => {
    if (!view && !busy) { api().getLesson(lessonId).then(l => setView(l.view)).catch(e => setNote(e.message)); }
  }, [lessonId]); // eslint-disable-line

  useLayoutEffect(() => {
    const calc = () => {
      if (!view || !box.current) return;
      const b = box.current.getBoundingClientRect();
      setLines(view.edges.map(e => {
        const A = refs.current[e.from]?.getBoundingClientRect(), B = refs.current[e.to]?.getBoundingClientRect();
        if (!A || !B) return null;
        const ax = A.left + A.width / 2 - b.left, ay = A.top + A.height / 2 - b.top, bx = B.left + B.width / 2 - b.left, by = B.top + B.height / 2 - b.top;
        // 상자 가장자리에서 시작·끝나도록 잘라 낸다
        const clip = (x: number, y: number, dx: number, dy: number, w: number, h: number) => {
          const t = Math.min(Math.abs((w / 2) / (dx || 1e-6)), Math.abs((h / 2) / (dy || 1e-6)));
          return [x + dx * t, y + dy * t];
        };
        const [x1, y1] = clip(ax, ay, bx - ax, by - ay, A.width, A.height);
        const [x2, y2] = clip(bx, by, ax - bx, ay - by, B.width + 8, B.height + 8);
        return { x1, y1, x2, y2, locked: e.locked, key: `${e.from}>${e.to}` };
      }).filter(Boolean) as typeof lines);
    };
    calc();
    const ro = new ResizeObserver(calc);
    if (box.current) ro.observe(box.current);
    return () => ro.disconnect();
  }, [view]);

  const act = async (op: DiagramOp) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await api().lessonAction(lessonId, op);
      setView(r.view);
      if (!r.ok) setNote(r.error);
      else if (op.op === 'submit' && !r.ended) { setAttempts(a => a + 1); setNote('아직이오. 다시 살펴보시오.'); }
      else setNote(null);
      if (r.ended) setEnding(r);
      return r;
    } catch (e) { setNote((e as Error).message); } finally { setBusy(false); }
  };

  if (!view) return <div className="phone" style={{ position: 'absolute', inset: 0, zIndex: 40, maxWidth: 'none' }}><div className="content">{note ?? '도식을 불러오는 중…'}</div></div>;
  const byId = Object.fromEntries(view.pieces.map(p => [p.pid, p]));
  const start = view.pieces.find(p => p.shape === 'terminal' && /^문제|^q$/.test(p.text ?? p.pid)) ?? view.pieces.find(p => p.shape === 'terminal');
  const terms = view.pieces.filter(p => p.shape === 'terminal');
  const end = terms.find(p => p !== start);
  const mids = view.pieces.filter(p => p.shape !== 'terminal');
  const canBuild = view.can_build ?? view.stage <= 1;
  const cur = sel ? byId[sel] : null;

  const tap = (pid: string) => {
    if (from && from !== pid) { act({ op: 'connect', args: { a: from, b: pid } }); setFrom(null); setSel(null); return; }
    setFrom(null);
    setSel(sel === pid ? null : pid);
  };
  const piece = (p: Piece) => <PieceBox key={p.pid} p={p} selected={sel === p.pid} from={from === p.pid} onTap={() => tap(p.pid)} refCb={el => { refs.current[p.pid] = el; }} />;

  return (
    <div className="phone" style={{ position: 'absolute', inset: 0, zIndex: 40, maxWidth: 'none' }}>
      <div className="header">
        <div><button className="iconbtn" onClick={onClose} aria-label="닫기">✕</button></div>
        <h1>서당</h1>
        <div className="right"><span className="tag blue">힌트 {view.stage}/4</span></div>
      </div>
      <div className="content">
        {view.instruction && <div className="msg" style={{ maxWidth: '100%', marginBottom: 10 }}><Face sp="structure" ch="珥" /><div className="col"><div className="name">이이 선생</div><div className="bubble them">{view.instruction}</div></div></div>}
        <div ref={box} className="card" style={{ position: 'relative', padding: 14 }}>
          <svg style={{ position: 'absolute', inset: 0, width: '100%', height: '100%', pointerEvents: 'none', overflow: 'visible' }}>
            <defs><marker id="ah" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#6f6760" /></marker>
              <marker id="ahr" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><path d="M0,0 L8,4 L0,8 z" fill="#c8432f" /></marker></defs>
            {lines.map(l => <line key={l.key} x1={l.x1} y1={l.y1} x2={l.x2} y2={l.y2} stroke={l.locked ? '#6f6760' : '#c8432f'} strokeWidth={2} markerEnd={`url(#${l.locked ? 'ah' : 'ahr'})`} />)}
          </svg>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 26, position: 'relative' }}>
            {start && <div style={{ width: '70%', alignSelf: 'center' }}>{piece(start)}</div>}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '26px 22px', minHeight: 60 }}>
              {mids.map(piece)}
              {mids.length === 0 && <div className="muted small" style={{ gridColumn: '1/-1', textAlign: 'center', alignSelf: 'center' }}>아래에서 도형을 골라 놓으세요</div>}
            </div>
            {end && <div style={{ width: '70%', alignSelf: 'center' }}>{piece(end)}</div>}
          </div>
        </div>

        {from && <div className="notice" style={{ marginTop: 10 }}>화살표가 향할 도형을 누르세요. <button className="chip" onClick={() => setFrom(null)}>취소</button></div>}
        {note && <div className="err" style={{ marginTop: 10 }}>{note}</div>}

        {cur && !from && (
          <div className="card" style={{ marginTop: 10 }}>
            <div className="small muted">{LABEL[cur.shape]}{cur.shape_locked ? ' · 주어진 도형' : ''}</div>
            <div style={{ fontWeight: 600, margin: '2px 0 8px' }}>{cur.text ?? '(글귀 없음)'}</div>
            <div className="chips">
              {!cur.text_locked && <button className="chip" onClick={() => setOpts(true)}>글귀 넣기</button>}
              {cur.text && !cur.text_locked && <button className="chip" onClick={() => act({ op: 'clear_text', args: { pid: cur.pid } })}>글귀 빼기</button>}
              {canBuild && <button className="chip" onClick={() => setFrom(cur.pid)}>→ 화살표 잇기</button>}
              {!cur.shape_locked && <button className="chip" onClick={() => { act({ op: 'remove_piece', args: { pid: cur.pid } }); setSel(null); }}>도형 지우기</button>}
            </div>
          </div>
        )}

        {canBuild && (
          <div style={{ marginTop: 12 }}>
            <div className="small muted" style={{ marginBottom: 6 }}>도형 놓기</div>
            <div className="chips">
              {(['rect', 'parallelogram', 'hexagon', 'diamond'] as Shape[]).map(s => (
                <button key={s} className="chip" onClick={async () => { const r = await act({ op: 'place_shape', args: { shape: s } }); if (r?.result?.pid) setSel(r.result.pid); }}>
                  <span style={{ width: 16, height: 12, background: STYLE[s].bg, clipPath: STYLE[s].clip, borderRadius: STYLE[s].radius ? 2 : 0, display: 'inline-block', border: '1px solid rgba(0,0,0,.15)' }} />{LABEL[s].split(' · ')[1]}
                </button>
              ))}
            </div>
          </div>
        )}
        {view.edges.length > 0 && (
          <div style={{ marginTop: 12 }}>
            <div className="small muted" style={{ marginBottom: 6 }}>이은 화살표</div>
            <div className="list" style={{ gap: 6 }}>
              {view.edges.map(e => (
                <div key={`${e.from}>${e.to}`} className="row small" style={{ alignItems: 'center', background: '#fffdf8', borderRadius: 10, padding: '6px 10px' }}>
                  <span>{(byId[e.from]?.text ?? '빈 도형').slice(0, 14)} → {(byId[e.to]?.text ?? '빈 도형').slice(0, 14)}</span>
                  <span style={{ flex: 'none' }}>{e.locked ? <span className="tag gray">주어짐</span> : <button className="chip" onClick={() => act({ op: 'disconnect', args: { a: e.from, b: e.to } })}>✕</button>}</span>
                </div>
              ))}
            </div>
          </div>
        )}
        <div className="small muted" style={{ marginTop: 12 }}>도형을 눌러 고른 뒤 글귀를 넣고, 화살표로 이으세요. 근거·전제·반론은 주장으로, 주장은 결론으로 이어집니다.{attempts > 0 && ` (제출 ${attempts}번)`}</div>
      </div>
      <div className="bottom">
        <div className="row">
          <button className="btn light" disabled={busy} onClick={() => act({ op: 'give_up' })}>잘 모르겠어요</button>
          <button className="btn dark" disabled={busy} onClick={() => act({ op: 'submit' })}>제출</button>
        </div>
      </div>

      {opts && cur && (
        <Sheet onClose={() => setOpts(false)}>
          <b>보기에서 글귀 고르기</b>
          <div className="list" style={{ marginTop: 10, gap: 8 }}>
            {view.options.length === 0 && <div className="muted small">남은 보기가 없어요.</div>}
            {view.options.map(o => <button key={o} className="card" style={{ textAlign: 'left', padding: 12, fontSize: 14 }} onClick={() => { act({ op: 'put_text', args: { pid: cur.pid, text: o } }); setOpts(false); }}>{o}</button>)}
          </div>
        </Sheet>
      )}
      {ending && (
        <div className="scrim center">
          <div className="dialog" style={{ textAlign: 'center' }}>
            <div style={{ display: 'flex', justifyContent: 'center', margin: '0 auto 10px' }}><Face sp="structure" ch="珥" size={64} /></div>
            <h3 className="serif" style={{ margin: '0 0 8px' }}>{ending.result?.ending === 'perfect' ? '단번에 맞혔소!' : '도식 수업을 마쳤소'}</h3>
            <div style={{ fontSize: 14, marginBottom: 16 }}>{ending.result?.message ?? ending.turn?.messages.find(m => m.speaker === 'structure')?.text}</div>
            <button className="btn dark" onClick={() => onEnded(ending)}>훈장님께 돌아가기</button>
          </div>
        </div>
      )}
    </div>
  );
}
