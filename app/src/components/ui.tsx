import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useNavigate } from 'react-router-dom';
import { createPortal } from 'react-dom';
import { GRADE_INFO, type Ranking } from '../api/services';

export function Screen({ title, back, onBack, right, children, bottom, menu, sun = true }: {
  title?: ReactNode; back?: boolean; onBack?: () => void; right?: ReactNode; children: ReactNode; bottom?: ReactNode; menu?: boolean; sun?: boolean;
}) {
  const nav = useNavigate();
  const [open, setOpen] = useState(false);
  return (
    <div className="phone">
      {sun && <div className="sun" />}
      <div className="header">
        <div>
          {back && <button className="iconbtn" aria-label="뒤로" onClick={() => (onBack ? onBack() : nav(-1))}>‹</button>}
          {menu && <button className="iconbtn" aria-label="메뉴" onClick={() => setOpen(true)}>☰</button>}
        </div>
        <h1>{title}</h1>
        <div className="right">{right}</div>
      </div>
      <div className="content">{children}</div>
      {bottom && <div className="bottom">{bottom}</div>}
      {open && <SideMenu onClose={() => setOpen(false)} />}
    </div>
  );
}

export function SideMenu({ onClose }: { onClose: () => void }) {
  const nav = useNavigate();
  const here = location.hash.replace('#', '') || '/';
  const items: [string, string, string?][] = [
    ['/', '과거시험'], ['/seodang', '서당'], ['/history', '답안 제출 이력'], ['/others', '다른 사람 글 보기', 'MVP 이후'], ['/settings', '설정'],
  ];
  return (
    <>
      <div className="scrim" onClick={onClose} />
      <div className="drawer">
        <div className="row" style={{ alignItems: 'center', marginBottom: 14 }}>
          <h2 className="serif" style={{ margin: 0, fontSize: 22 }}>메뉴</h2>
          <div style={{ flex: 'none' }}><button className="iconbtn" onClick={onClose}>✕</button></div>
        </div>
        {items.map(([p, label, sub]) => (
          <button key={p} className={`menuitem ${here === p ? 'on' : ''}`} onClick={() => { onClose(); nav(p); }}>
            <span>{label} {sub && <small>· {sub}</small>}</span><span>›</span>
          </button>
        ))}
        <div style={{ marginTop: 'auto' }} className="small muted">조선논술대전</div>
      </div>
    </>
  );
}

// 시트·대화상자는 스크롤 영역이 아니라 휴대폰 틀(.phone) 전체를 덮도록 맨 위 틀에 붙인다
export function Portal({ children }: { children: ReactNode }) {
  const all = document.querySelectorAll('.phone');
  const target = all[all.length - 1];
  return target ? createPortal(children, target) : <>{children}</>;
}

// 시트를 아래로 끌어내리면 닫는다. 터치는 시트 어디서나(맨 위까지 스크롤된 상태에서), 마우스는 위쪽 손잡이에서.
function useDragClose(on: boolean, onClose: () => void) {
  const ref = useRef<HTMLDivElement>(null);
  const close = useRef(onClose);
  useEffect(() => { close.current = onClose; });
  useEffect(() => {
    const el = ref.current;
    const grab = el?.querySelector<HTMLElement>('.grab');
    if (!on || !el || !grab) return;
    let y0: number | null = null, dy = 0;
    const start = (y: number) => { y0 = y; dy = 0; el.style.transition = 'none'; };
    const move = (y: number) => { dy = Math.max(0, y - (y0 ?? y)); el.style.transform = dy ? `translateY(${dy}px)` : ''; };
    const end = (ok: boolean) => {
      if (y0 === null) return;
      y0 = null;
      if (ok && dy > 70) { close.current(); return; }
      el.style.transition = 'transform .15s';
      el.style.transform = '';
    };
    const ts = (e: TouchEvent) => { if (e.touches.length === 1 && el.scrollTop <= 0) start(e.touches[0].clientY); else end(false); };
    const tm = (e: TouchEvent) => {
      if (y0 === null) return;
      const y = e.touches[0].clientY;
      if (!dy && y < y0) { y0 = null; return; } // 위로 밀면 평소처럼 내용 스크롤
      if (e.cancelable) e.preventDefault();
      move(y);
    };
    const te = () => end(true), tc = () => end(false);
    const pd = (e: PointerEvent) => { if (e.pointerType === 'mouse') { grab.setPointerCapture(e.pointerId); start(e.clientY); } };
    const pm = (e: PointerEvent) => { if (e.pointerType === 'mouse' && y0 !== null) move(e.clientY); };
    const pu = (e: PointerEvent) => { if (e.pointerType === 'mouse') end(e.type === 'pointerup'); };
    el.addEventListener('touchstart', ts, { passive: true });
    el.addEventListener('touchmove', tm, { passive: false });
    el.addEventListener('touchend', te);
    el.addEventListener('touchcancel', tc);
    grab.addEventListener('pointerdown', pd);
    grab.addEventListener('pointermove', pm);
    grab.addEventListener('pointerup', pu);
    grab.addEventListener('pointercancel', pu);
    return () => {
      el.removeEventListener('touchstart', ts);
      el.removeEventListener('touchmove', tm);
      el.removeEventListener('touchend', te);
      el.removeEventListener('touchcancel', tc);
      grab.removeEventListener('pointerdown', pd);
      grab.removeEventListener('pointermove', pm);
      grab.removeEventListener('pointerup', pu);
      grab.removeEventListener('pointercancel', pu);
    };
  }, [on]);
  return ref;
}

export function Sheet({ onClose, drag = false, children }: { onClose: () => void; drag?: boolean; children: ReactNode }) {
  const ref = useDragClose(drag, onClose);
  return (
    <Portal><div className="scrim" onClick={onClose}>
      <div className="sheet" ref={ref} onClick={e => e.stopPropagation()}><div className={drag ? 'grab wide' : 'grab'} />{children}</div>
    </div></Portal>
  );
}

export function Dialog({ title, body, ok, cancel, onOk, onCancel }: { title: string; body?: ReactNode; ok: string; cancel?: string; onOk: () => void; onCancel?: () => void }) {
  return (
    <Portal><div className="scrim center" onClick={onCancel}>
      <div className="dialog" onClick={e => e.stopPropagation()}>
        <h3 style={{ margin: '0 0 6px', fontSize: 18 }}>{title}</h3>
        {body && <div className="muted" style={{ fontSize: 13, marginBottom: 16 }}>{body}</div>}
        <div className="row">
          {cancel && <button className="btn light sm" onClick={onCancel}>{cancel}</button>}
          <button className="btn dark sm" onClick={onOk}>{ok}</button>
        </div>
      </div>
    </div></Portal>
  );
}

export function useToast(): [ReactNode, (s: string) => void] {
  const [msg, setMsg] = useState<string | null>(null);
  useEffect(() => { if (!msg) return; const t = setTimeout(() => setMsg(null), 2200); return () => clearTimeout(t); }, [msg]);
  return [msg ? <Portal><div className="toast">{msg}</div></Portal> : null, setMsg];
}

export function Seal({ grade, big }: { grade: Ranking['grade']; big?: boolean }) {
  const s = GRADE_INFO[grade].seal;
  return <div className={`seal ${big ? 'big' : ''} ${grade === '응시생' ? 'gray' : ''}`}>{s.slice(0, 1)}<br />{s.slice(1)}</div>;
}

export function Dots({ score }: { score: number }) {
  return <span className="dots">{[0, 1, 2].map(i => <span key={i} className={i < score ? '' : 'off'}>●</span>)}</span>;
}

export function Loading({ text }: { text?: string }) {
  return <div style={{ display: 'grid', placeItems: 'center', gap: 12, padding: 40 }}><div className="spinner" />{text && <div className="muted small">{text}</div>}</div>;
}

export function ErrorBox({ error, onRetry }: { error: string; onRetry?: () => void }) {
  return (
    <div className="err">
      {error}
      {onRetry && <div style={{ marginTop: 8 }}><button className="chip" onClick={onRetry}>다시 시도</button></div>}
    </div>
  );
}

export const AREA_COLOR = { 표현: 'var(--red)', 구성: 'var(--blue)', 내용: 'var(--yellow)' } as const;

// scrollIntoView는 overflow:hidden인 휴대폰 틀까지 밀어 올려 머리글이 화면 밖으로 나간다. 대화 영역(.content)만 내린다.
export function scrollToEnd(el: HTMLElement | null) {
  const box = el?.closest('.content') as HTMLElement | null;
  if (box) box.scrollTo({ top: box.scrollHeight, behavior: 'smooth' });
}
