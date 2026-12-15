import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type ReactNode, type RefObject } from 'react';
import { useLocation, useNavigate } from 'react-router-dom';
import { createPortal } from 'react-dom';
import { GRADE_INFO, type Ranking } from '../api/services';

export function Screen({ title, back, onBack, right, children, bottom, tabs, fill, sun = true, sub }: {
  title?: ReactNode; back?: boolean; onBack?: () => void; right?: ReactNode; children: ReactNode; bottom?: ReactNode; sun?: boolean;
  tabs?: boolean; // 하단 플로팅 탭 바를 보인다(탭 화면 5개에서만)
  fill?: boolean; // 본문을 화면 높이에 맞춰 세로로 채운다(본문 전체 대신 안쪽 칸이 각자 스크롤)
  sub?: ReactNode; // 대제목 아래 줄(예: 서당 진행 단계)
}) {
  const nav = useNavigate();
  return (
    <div className="phone">
      {sun && <div className="sun" />}
      {title || back || right ? (
        <div className="header">
          <div>
            {back && <button className="iconbtn" aria-label="뒤로" onClick={() => (onBack ? onBack() : nav(-1))}>‹</button>}
          </div>
          <h1>{title}</h1>
          <div className="right">{right}</div>
        </div>
      ) : <div className="header-gap" />}
      {sub}
      <div className={`content${fill ? ' fill' : ''}`}>{children}</div>
      {bottom && <div className="bottom">{bottom}</div>}
      {tabs && <TabBar />}
    </div>
  );
}

/** 칸 안에서 스크롤할 내용이 아래에 더 남았는지(“아래로 더 있어요” 표시·아래쪽 흐림용). deps가 바뀌면(보여 주는 글이 바뀌면) 다시 잰다. */
export function useMoreBelow<T extends HTMLElement>(deps: unknown[] = []): [RefObject<T | null>, boolean] {
  const ref = useRef<T>(null);
  const [more, setMore] = useState(false);
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const check = () => setMore(el.scrollHeight - el.scrollTop - el.clientHeight > 4);
    check();
    const ro = new ResizeObserver(check);
    ro.observe(el);
    el.addEventListener('scroll', check, { passive: true });
    return () => { ro.disconnect(); el.removeEventListener('scroll', check); };
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  return [ref, more];
}

// 하단 플로팅 탭 바(토스형). 예전 ☰ 사이드 메뉴의 다섯 항목을 그대로 옮겼다.
const TABS = [
  ['/', '과거시험', 'exam'], ['/seodang', '서당', 'seodang'], ['/history', '글 제출 이력', 'history'],
  ['/others', '다른 사람 글', 'others'], ['/settings', '설정', 'settings'],
] as const;
const TAB_ICON: Record<(typeof TABS)[number][2], ReactNode> = {
  exam: <><path d="M6 3h9l4 4v14H6z" /><path d="M14 3v5h5" /><path d="M9 12h7" /><path d="M9 16h5" /></>,
  seodang: <><path d="M3 11l9-7 9 7" /><path d="M5 9.5V20h14V9.5" /><path d="M10 20v-5h4v5" /></>,
  history: <><circle cx="12" cy="12" r="9" /><path d="M12 7v5l3.2 2" /></>,
  others: <><circle cx="9" cy="8" r="3.2" /><path d="M3 20c0-3.3 2.7-6 6-6s6 2.7 6 6" /><path d="M15.5 4.8a3.2 3.2 0 0 1 0 6.3" /><path d="M17.5 14.3c2.2.7 3.5 3 3.5 5.7" /></>,
  settings: <><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06A1.65 1.65 0 0 0 4.68 15a1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06A1.65 1.65 0 0 0 9 4.68a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06A1.65 1.65 0 0 0 19.4 9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1z" /></>,
};

// 화면마다 탭 바가 새로 그려지므로, 바로 전 탭 위치를 기억해 두었다가 거기서 강조 배경이 미끄러져 오게 한다
let lastTab = -1;

export function TabBar() {
  const nav = useNavigate();
  const { pathname } = useLocation();
  const idx = TABS.findIndex(([p]) => p === pathname);
  const [pos, setPos] = useState(() => (lastTab >= 0 ? lastTab : idx));
  useEffect(() => {
    lastTab = idx;
    // 첫 그림(전 탭 위치)이 화면에 나간 다음 프레임에 옮겨야 미끄러짐이 보인다
    let r2 = 0;
    const r1 = requestAnimationFrame(() => { r2 = requestAnimationFrame(() => setPos(idx)); });
    return () => { cancelAnimationFrame(r1); cancelAnimationFrame(r2); };
  }, [idx]);
  return (
    <nav className="tabbar" aria-label="메뉴">
      {idx >= 0 && <span className="tab-ind" style={{ '--i': pos } as CSSProperties} aria-hidden="true" />}
      {TABS.map(([p, label, icon]) => {
        const on = pathname === p;
        return (
          // 탭끼리 오갈 때는 기록을 쌓지 않는다(뒤로 가기를 눌러도 탭 사이를 되짚지 않게)
          <button key={p} className={`tab${on ? ' on' : ''}`} aria-current={on ? 'page' : undefined} onClick={() => !on && nav(p, { replace: true })}>
            <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={on ? 2.1 : 1.8} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">{TAB_ICON[icon]}</svg>
            <span>{label}</span>
          </button>
        );
      })}
    </nav>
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

/** 숫자가 0에서 to까지 올라가며 나타난다(평가 결과의 상위 % 등). 움직임 줄이기 설정이면 바로 보인다. */
export function CountUp({ to, delay = 0, ms = 900 }: { to: number; delay?: number; ms?: number }) {
  const reduce = typeof matchMedia === 'function' && matchMedia('(prefers-reduced-motion: reduce)').matches;
  const [v, setV] = useState(reduce ? to : 0);
  useEffect(() => {
    if (reduce) return;
    let raf = 0;
    const t0 = performance.now() + delay;
    const step = (now: number) => {
      const p = Math.min(1, Math.max(0, (now - t0) / ms));
      setV(to * (1 - Math.pow(1 - p, 3))); // 끝으로 갈수록 천천히
      if (p < 1) raf = requestAnimationFrame(step);
    };
    raf = requestAnimationFrame(step);
    return () => cancelAnimationFrame(raf);
  }, [to, delay, ms, reduce]);
  const digits = Math.min(2, (String(to).split('.')[1] ?? '').length); // 원래 수의 소수 자리 그대로(12.4 → 한 자리)
  return <>{v.toFixed(digits)}</>;
}
