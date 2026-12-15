// 구성 스승(정약용 선생) 도식 수업 화면 — 서버 structure_teacher.view()의 6유형 칸 모델(slots·pieces[role]·options·missing·stage)을 그린다.
// 조작은 모두 lessonAction(op)으로 보내고(서버 또는 로컬 목업), 돌아온 view를 그린다.
//   칸 놓기(place_slot) → 칸에 보기 글귀 넣기(put_text) → 화살표 잇기(connect) → 제출(submit) / 잘 모르겠어요(give_up, 힌트 4단계까지)
import { useEffect, useState } from 'react';
import { api } from '../api/backend';
import type { ActionResponse, DiagramOp, DiagramView, Piece } from '../api/types';
import { buildTree, canLinkFrom, linkTargets, noteFor, roleStyle, type Note, type TreeNode } from './diagramModel';
import { Sheet } from './ui';
import Face from './Face';
import OriginalPeek from './OriginalPeek';

function PieceBox({ view, p, selected, target, linking, onTap }: {
  view: DiagramView; p: Piece; selected: boolean; target: boolean; linking: boolean; onTap: () => void;
}) {
  const s = roleStyle(view, p.role);
  const anchor = view.slots.find(x => x.role === p.role)?.anchor;
  const ring = selected ? 'var(--red)' : target ? '#2f8a45' : 'transparent';
  const unlinked = view.can_build && canLinkFrom(view, p) && !view.edges.some(e => e.from === p.pid);
  return (
    <button type="button" className="dg-piece" onClick={onTap} data-pid={p.pid}
      style={{ background: p.text ? s.bg : '#fffdf8', color: anchor && p.text ? s.fg : 'var(--ink)', borderColor: s.line, borderStyle: p.text ? 'solid' : 'dashed', boxShadow: `0 0 0 2.5px ${ring}`, opacity: linking && !target && !selected ? .5 : 1 }}>
      <span className="dg-role" style={{ background: s.line }}>{p.role_label}{p.tag ? ` · ${p.tag}` : ''}</span>
      <span className="dg-text">{p.text ?? <span style={{ opacity: .6 }}>빈 칸 · 눌러서 글귀를 넣으세요</span>}</span>
      {unlinked && <span className="dg-flag">화살표 없음</span>}
    </button>
  );
}

export default function DiagramBoard({ lessonId, initial, submissionId, onEnded, onClose }: {
  lessonId: string; initial?: DiagramView; onEnded: (r: ActionResponse) => void; onClose: () => void;
  submissionId?: string; // 수업 받는 내 글(오른쪽 위 동그라미로 원문을 볼 수 있게)
}) {
  const [view, setView] = useState<DiagramView | null>(initial ?? null);
  const [sel, setSel] = useState<string | null>(null);
  const [linkFrom, setLinkFrom] = useState<string | null>(null);
  const [opts, setOpts] = useState(false);
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<Note | null>(null);
  const [ending, setEnding] = useState<ActionResponse | null>(null);
  const [attempts, setAttempts] = useState(0);

  // 서버가 준 첫 view가 없으면(또는 다시 열면) 지금 상태를 받아 온다
  useEffect(() => {
    api().getLesson(lessonId).then(l => setView(l.view)).catch(e => { if (!initial) setNote({ kind: 'err', text: (e as Error).message }); });
  }, [lessonId]); // eslint-disable-line

  const act = async (op: DiagramOp) => {
    if (busy) return;
    setBusy(true);
    try {
      const r = await api().lessonAction(lessonId, op);
      setView(r.view);
      setNote(noteFor(op, r));
      if (op.op === 'submit') setAttempts(a => a + 1);
      if (op.op === 'give_up') { setSel(null); setLinkFrom(null); }
      if (r.ended) setEnding(r);
      return r;
    } catch (e) { setNote({ kind: 'err', text: (e as Error).message }); } finally { setBusy(false); }
  };

  if (!view) {
    return (
      <div className="phone" style={{ position: 'absolute', inset: 0, zIndex: 40, maxWidth: 'none' }}>
        <div className="header"><div><button className="iconbtn" onClick={onClose} aria-label="닫기">✕</button></div><h1>도식 수업</h1><div className="right" /></div>
        <div className="content">{note ? <div className="err">{note.text}</div> : '도식을 불러오는 중…'}</div>
      </div>
    );
  }
  const byId = Object.fromEntries(view.pieces.map(p => [p.pid, p]));
  const cur = sel ? byId[sel] : null;
  const canBuild = view.can_build ?? view.stage <= 1;
  const targets = linkFrom ? new Set(linkTargets(view, linkFrom).map(p => p.pid)) : null;
  const placeable = view.slots.filter(s => !s.anchor);
  const filled = view.pieces.filter(p => p.text).length;
  const finished = !!ending || view.stage >= 4;

  const tap = (pid: string) => {
    if (linkFrom) {
      // 규칙에 맞지 않는 칸을 눌러도 서버에 보내, 서버가 주는 안내("'결론' 칸은 '근거' 칸에 이을 수 없다")를 띄운다
      if (pid !== linkFrom) act({ op: 'connect', args: { a: linkFrom, b: pid } });
      setLinkFrom(null);
      return;
    }
    setSel(sel === pid ? null : pid);
  };
  const draw = (n: TreeNode) => (
    <div key={n.piece.pid} className="dg-node">
      <PieceBox view={view} p={n.piece} selected={sel === n.piece.pid && !linkFrom} target={!!targets?.has(n.piece.pid)} linking={!!linkFrom} onTap={() => tap(n.piece.pid)} />
      {n.children.length > 0 && <div className="dg-kids" style={{ borderColor: roleStyle(view, n.piece.role).line }}>{n.children.map(draw)}</div>}
    </div>
  );
  const outs = cur ? view.edges.filter(e => e.from === cur.pid) : [];
  const ins = cur ? view.edges.filter(e => e.to === cur.pid) : [];

  return (
    <div className="phone" style={{ position: 'absolute', inset: 0, zIndex: 40, maxWidth: 'none' }}>
      <div className="header">
        <div><button className="iconbtn" onClick={onClose} aria-label="닫기">✕</button></div>
        <h1>도식 수업</h1>
        <div className="right" style={{ alignItems: 'center', gap: 8 }}><span className="tag blue">힌트 {view.stage}/4</span><OriginalPeek submissionId={submissionId} /></div>
      </div>
      <div className="content">
        {view.instruction && <div className="msg" style={{ maxWidth: '100%', marginBottom: 10 }}><Face sp="structure" ch="珥" /><div className="col"><div className="name">정약용 선생</div><div className="bubble them">{view.instruction}</div></div></div>}
        <div className="row small" style={{ alignItems: 'center', marginBottom: 6 }}>
          <span><span className="tag gray">{view.type_label}</span>{view.relation && view.relation !== '해당 없음' && <span className="tag gray" style={{ marginLeft: 4 }}>{view.relation}</span>}</span>
          <span className="muted" style={{ flex: 'none' }}>글귀 {filled}/{filled + view.options.length} · 화살표 {view.edges.length}</span>
        </div>

        <div className="card dg-board">
          <div className="small muted" style={{ marginBottom: 8 }}>화살표는 안쪽 칸 → 바깥 칸으로 이어져요(근거가 입장을, 뒷받침이 근거를 받쳐요)</div>
          {buildTree(view).map(draw)}
          {view.missing.length > 0 && (
            <div style={{ marginTop: 10 }}>
              <div className="small muted" style={{ marginBottom: 4 }}>자네 글에 없는 자리(이번에는 채우지 않아도 돼요)</div>
              <div className="chips">{view.missing.map((m, i) => <span key={m.role + i} className="chip" style={{ opacity: .5, borderStyle: 'dashed' }}>{m.role_label}</span>)}</div>
            </div>
          )}
        </div>

        {linkFrom && <div className="notice" style={{ marginTop: 10 }}>‘{byId[linkFrom]?.role_label}’ 칸이 향할 칸을 누르세요. 초록 테두리가 이을 수 있는 칸이에요. <button className="chip" onClick={() => setLinkFrom(null)}>취소</button></div>}
        {note && <div className={note.kind === 'err' ? 'err' : 'notice'} role={note.kind === 'err' ? 'alert' : 'status'} style={{ marginTop: 10 }}>{note.text}</div>}

        {cur && !linkFrom && (
          <div className="card" style={{ marginTop: 10 }}>
            <div className="small muted">{cur.role_label}{cur.role_locked ? ' · 주어진 칸' : ''}{cur.text_locked ? ' · 주어진 글귀' : ''}</div>
            <div style={{ fontWeight: 600, margin: '2px 0 8px' }}>{cur.text ?? '(글귀 없음)'}</div>
            {(outs.length > 0 || ins.length > 0) && (
              <div className="list small" style={{ gap: 4, marginBottom: 8 }}>
                {outs.map(e => <div key={`o${e.to}`} className="row" style={{ alignItems: 'center' }}><span>→ {byId[e.to]?.role_label}: {(byId[e.to]?.text ?? '빈 칸').slice(0, 16)}</span><span style={{ flex: 'none' }}>{e.locked ? <span className="tag gray">주어짐</span> : <button className="chip" onClick={() => act({ op: 'disconnect', args: { a: e.from, b: e.to } })}>화살표 빼기</button>}</span></div>)}
                {ins.map(e => <div key={`i${e.from}`} className="muted">← {byId[e.from]?.role_label}: {(byId[e.from]?.text ?? '빈 칸').slice(0, 16)}</div>)}
              </div>
            )}
            <div className="chips">
              {!cur.text_locked && <button className="chip" onClick={() => setOpts(true)}>{cur.text ? '글귀 바꾸기' : '글귀 넣기'}</button>}
              {cur.text && !cur.text_locked && <button className="chip" onClick={() => act({ op: 'clear_text', args: { pid: cur.pid } })}>글귀 빼기</button>}
              {canBuild && canLinkFrom(view, cur) && <button className="chip" onClick={() => setLinkFrom(cur.pid)}>→ 화살표 잇기</button>}
              {!cur.role_locked && <button className="chip" onClick={() => { act({ op: 'remove_piece', args: { pid: cur.pid } }); setSel(null); }}>칸 지우기</button>}
            </div>
          </div>
        )}

        {canBuild && !linkFrom && (
          <div style={{ marginTop: 12 }}>
            <div className="small muted" style={{ marginBottom: 6 }}>칸 놓기 · 남은 보기 {view.options.length}개</div>
            <div className="chips">
              {placeable.map(s => {
                const st = roleStyle(view, s.role);
                return (
                  <button key={s.role} className="chip" disabled={busy} onClick={async () => { const r = await act({ op: 'place_slot', args: { role: s.role } }); if (r?.ok && r.result?.pid) { setSel(r.result.pid); setOpts(true); } }}>
                    <span style={{ width: 12, height: 12, borderRadius: 3, background: st.bg, border: `1.5px solid ${st.line}`, display: 'inline-block' }} />{s.label}
                  </button>
                );
              })}
            </div>
          </div>
        )}
        <div className="small muted" style={{ marginTop: 12 }}>
          칸을 놓고 보기에서 글귀를 넣은 뒤, 칸을 눌러 화살표로 이으세요. 막히면 ‘잘 모르겠어요’로 힌트를 받을 수 있어요(힌트 3 다음에는 답이 모두 공개되고 수업이 끝나요).{attempts > 0 && ` (제출 ${attempts}번)`}
        </div>
      </div>
      <div className="bottom">
        {finished ? (
          // 힌트 4(답 공개)나 정답으로 끝난 뒤에는 힌트·제출 버튼을 없앤다(QA 12/15 N6)
          <div className="row" style={{ alignItems: 'center' }}>
            <span className="small muted">도식 수업을 마쳤어요</span>
            <button className="btn dark" style={{ flex: 'none' }} onClick={() => (ending ? onEnded(ending) : onClose())}>{ending ? '훈장님께 돌아가기' : '닫기'}</button>
          </div>
        ) : (
          <div className="row">
            {/* 힌트 3까지 받은 뒤의 '잘 모르겠어요'는 답을 모두 보여 주고 수업을 마친다 */}
            <button className="btn light" disabled={busy} onClick={() => act({ op: 'give_up' })}>{view.stage >= 3 ? '잘 모르겠어요 · 답 보기' : `잘 모르겠어요 · 힌트 ${view.stage + 1}`}</button>
            <button className="btn dark" disabled={busy} onClick={() => act({ op: 'submit' })}>제출</button>
          </div>
        )}
      </div>

      {opts && cur && (
        <Sheet onClose={() => setOpts(false)}>
          <b>‘{cur.role_label}’ 칸에 넣을 글귀 고르기</b>
          <div className="list" style={{ marginTop: 10, gap: 8 }}>
            {view.options.length === 0 && <div className="muted small">남은 보기가 없어요. 다른 칸의 글귀를 빼면 다시 고를 수 있어요.</div>}
            {view.options.map(o => <button key={o} className="card" style={{ textAlign: 'left', padding: 12, fontSize: 14 }} onClick={() => { act({ op: 'put_text', args: { pid: cur.pid, text: o } }); setOpts(false); }}>{o}</button>)}
          </div>
        </Sheet>
      )}
      {ending && (
        <div className="scrim center">
          <div className="dialog" style={{ textAlign: 'center' }}>
            <div style={{ display: 'flex', justifyContent: 'center', margin: '0 auto 10px' }}><Face sp="structure" ch="珥" size={64} /></div>
            <h3 className="serif" style={{ margin: '0 0 8px' }}>{ending.result?.result?.ending === 'perfect' ? '단번에 맞혔소!' : '도식 수업을 마쳤소'}</h3>
            <div style={{ fontSize: 14, marginBottom: 16 }}>{ending.result?.result?.message ?? ending.turn?.messages.find(m => m.speaker === 'structure')?.text}</div>
            <button className="btn dark" onClick={() => onEnded(ending)}>훈장님께 돌아가기</button>
          </div>
        </div>
      )}
    </div>
  );
}
