// 원고지(20칸) 보기·쓰기. 숨은 textarea가 실제 입력을 받고(한글 조합 포함), 칸에는 글자와 커서를 그린다.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

const COLS = 20;
interface Cell { ch: string; idx: number } // idx: 원문 위치(-1 = 빈 칸)

export function layout(text: string, minRows = 12) {
  const cells: Cell[] = [];
  let i = 0;
  const paras = text.split('\n');
  paras.forEach((p, pi) => {
    // 문단 첫 칸 들여쓰기
    cells.push({ ch: '', idx: -1 });
    for (const ch of p) {
      const col = cells.length % COLS;
      if (ch === ' ' && col === 0) { i++; continue; } // 줄 첫 칸에는 띄어쓰기를 두지 않는다
      cells.push({ ch: ch === ' ' ? '' : ch, idx: i });
      i++;
    }
    if (pi < paras.length - 1) {
      // 줄바꿈: 줄 끝까지 비우고, 줄바꿈 문자 자리를 기억한다
      cells.push({ ch: '', idx: i });
      i++;
      while (cells.length % COLS) cells.push({ ch: '', idx: -1 });
    }
  });
  while (cells.length < minRows * COLS || cells.length % COLS) cells.push({ ch: '', idx: -1 });
  return cells;
}

export default function Wongoji({ value, onChange, readOnly, uncertain = [], minRows = 12, target, note }: {
  value: string; onChange?: (v: string) => void; readOnly?: boolean; uncertain?: number[]; minRows?: number; target?: number; note?: string;
}) {
  const ta = useRef<HTMLTextAreaElement>(null);
  const [caret, setCaret] = useState(value.length);
  const [focused, setFocused] = useState(false);
  const cells = useMemo(() => {
    const v = layout(value, minRows);
    // 마지막 칸까지 꽉 차면 커서가 갈 다음 줄을 미리 만든다
    if (!readOnly && v[v.length - 1].idx >= 0) for (let k = 0; k < COLS; k++) v.push({ ch: '', idx: -1 });
    return v;
  }, [value, minRows, readOnly]);
  const unc = useMemo(() => new Set(uncertain), [uncertain]);
  const count = value.replace(/\s/g, '').length;

  // 커서 칸: 원문 caret 위치에 해당하는 칸(없으면 마지막 글자 다음 칸)
  const caretCell = useMemo(() => {
    let best = -1;
    for (let k = 0; k < cells.length; k++) if (cells[k].idx >= 0 && cells[k].idx < caret) best = k;
    let k = best + 1;
    if (best === -1) k = cells.findIndex(c => c.idx === -1) === 0 ? 1 : 0;
    else if (value[cells[best].idx] === '\n') k = Math.ceil(k / COLS) * COLS + 1; // 줄바꿈 뒤: 다음 줄 둘째 칸(첫 칸은 들여쓰기)
    return k;
  }, [cells, caret, value]);

  useEffect(() => { if (caret > value.length) setCaret(value.length); }, [value, caret]);
  const sync = () => { const t = ta.current; if (t) setCaret(t.selectionStart ?? value.length); };

  // 쓰는 칸이 키보드·아래 버튼에 가려지지 않게, 커서 칸을 스크롤 영역(.content) 안에 둔다
  const grid = useRef<HTMLDivElement>(null);
  // 숨은 입력칸을 쓰는 칸으로 옮긴다(브라우저가 글자를 칠 때마다 입력칸이 있는 곳으로 화면을 되돌리므로)
  useLayoutEffect(() => {
    const cell = grid.current?.children[caretCell] as HTMLElement | undefined;
    if (!cell || !ta.current) return;
    ta.current.style.left = `${cell.offsetLeft}px`;
    ta.current.style.top = `${cell.offsetTop + cell.offsetHeight / 2}px`;
  }, [caretCell]);
  useEffect(() => {
    if (!focused) return;
    const show = () => {
      const cell = grid.current?.children[caretCell];
      const box = cell?.closest('.content');
      if (!cell || !box) return;
      const c = cell.getBoundingClientRect(), b = box.getBoundingClientRect();
      if (c.bottom > b.bottom) box.scrollTop += c.bottom - b.bottom + 8;
      else if (c.top < b.top) box.scrollTop -= b.top - c.top + 8;
    };
    show();
    addEventListener('resize', show); // 키보드가 올라와 화면이 줄어들 때
    return () => removeEventListener('resize', show);
  }, [caretCell, focused]);

  const tapCell = (k: number) => {
    if (readOnly || !ta.current) return;
    let pos = value.length;
    for (let j = k; j < cells.length; j++) if (cells[j].idx >= 0) { pos = cells[j].idx; break; }
    ta.current.focus({ preventScroll: true });
    ta.current.setSelectionRange(pos, pos);
    setCaret(pos);
  };

  return (
    <div>
      <div className="wongoji" onClick={() => !readOnly && ta.current?.focus({ preventScroll: true })}>
        <div className="wg-grid" ref={grid}>
          {cells.map((c, k) => (
            <div key={k} onClick={e => { e.stopPropagation(); tapCell(k); }}
              className={`wg-cell ${c.idx >= 0 && unc.has(c.idx) ? 'unc' : ''} ${!readOnly && focused && k === caretCell ? 'caret' : ''}`}>{c.ch}</div>
          ))}
        </div>
        {!readOnly && (
          <textarea ref={ta} className="wg-hidden" value={value} aria-label="답안 입력"
            onChange={e => { onChange?.(e.target.value); setCaret(e.target.selectionStart); }}
            onSelect={sync} onKeyUp={sync} onFocus={() => { setFocused(true); sync(); }} onBlur={() => setFocused(false)} />
        )}
        {!readOnly && !value && !focused && (
          <div style={{ position: 'absolute', inset: 0, display: 'grid', placeItems: 'center', pointerEvents: 'none' }} className="muted small">원고지를 눌러 답안을 쓰세요</div>
        )}
      </div>
      <div className="wg-meta"><span><b>{count}자</b>{target ? ` / 권장 ${target}자` : ''}</span><span>{note}</span></div>
    </div>
  );
}
