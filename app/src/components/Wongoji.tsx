// 원고지(20칸) 보기·쓰기. 숨은 textarea가 실제 입력을 받고(한글 조합 포함), 칸에는 글자와 커서를 그린다.
import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';

const COLS = 20;
// idx: 원문 위치(-1 = 빈 칸). nl: 앞 문단이 줄을 꽉 채워 줄바꿈 칸을 따로 두지 않았을 때, 이 들여쓰기 칸에 그 줄바꿈 문자 위치를 적는다
interface Cell { ch: string; idx: number; nl?: number }

// 줄 첫 칸에 오지 않는 문장부호(원고지 규칙: 앞 줄 끝 칸에 앞 글자와 함께 쓴다). 여는 따옴표는 줄 첫 칸에 올 수 있어 뺀다.
const HANG = /^[,.!?，。、:;)\]}」』’”…·]$/;

// hang: 화면용 배치에서만 문장부호를 앞 줄 끝 칸에 붙인다(QA 12/14 U3).
// 글자 수(wongojiCount)는 서버 hunjang/wongoji.py·eval_llm 평가JSON.py와 같아야 해서 붙이지 않은 규칙(hang=false)으로 센다.
export function layout(text: string, minRows = 12, hang = true) {
  const cells: Cell[] = [];
  let i = 0;
  let nl: number | undefined;
  const paras = text.split('\n');
  paras.forEach((p, pi) => {
    // 문단 첫 칸 들여쓰기
    cells.push(nl === undefined ? { ch: '', idx: -1 } : { ch: '', idx: -1, nl });
    nl = undefined;
    for (const ch of p) {
      const col = cells.length % COLS;
      if (ch === ' ' && col === 0) { i++; continue; } // 줄 첫 칸에는 띄어쓰기를 두지 않는다
      const prev = cells[cells.length - 1];
      if (hang && col === 0 && HANG.test(ch) && prev && prev.idx >= 0 && prev.ch) { prev.ch += ch; i++; continue; }
      cells.push({ ch: ch === ' ' ? '' : ch, idx: i });
      i++;
    }
    if (pi < paras.length - 1) {
      // 줄바꿈: 줄 끝까지 비우고, 줄바꿈 문자 자리를 기억한다.
      // 문단이 줄 끝 칸까지 꽉 찼으면 빈 줄을 만들지 않고 바로 다음 줄에서 새 문단을 시작한다(자리는 다음 들여쓰기 칸 nl에)
      if (cells.length % COLS) cells.push({ ch: '', idx: i });
      else nl = i;
      i++;
      while (cells.length % COLS) cells.push({ ch: '', idx: -1 });
    }
  });
  while (cells.length < minRows * COLS || cells.length % COLS) cells.push({ ch: '', idx: -1 });
  return cells;
}

/** 원고지 글자 수: layout() 규칙(문단 첫 칸 들여쓰기, 띄어쓰기 한 칸, 문단 끝 남은 칸 비움, 줄 첫 칸 띄어쓰기 생략)으로
 *  칸에 놓았을 때 마지막 글자가 놓인 칸 번호. 서버 hunjang/wongoji.py·eval_llm/direct545/평가JSON.py와 같은 규칙. */
export function wongojiCount(text: string) {
  const cells = layout(text.replace(/\r\n?/g, '\n'), 0, false);
  for (let k = cells.length - 1; k >= 0; k--) if (cells[k].ch.trim()) return k + 1;
  return 0;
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
  const count = wongojiCount(value);

  // 커서 칸: 원문 caret 위치에 해당하는 칸(없으면 마지막 글자 다음 칸)
  const caretCell = useMemo(() => {
    let best = -1;
    for (let k = 0; k < cells.length; k++) {
      const c = cells[k];
      if ((c.idx >= 0 && c.idx < caret) || (c.nl !== undefined && c.nl < caret)) best = k;
    }
    let k = best + 1;
    if (best === -1) k = cells.findIndex(c => c.idx === -1) === 0 ? 1 : 0;
    else if (cells[best].nl !== undefined) k = best + 1; // 줄을 꽉 채운 문단 뒤: 새 문단 들여쓰기 칸 다음 칸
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
              className={`wg-cell ${c.idx >= 0 && unc.has(c.idx) ? 'unc' : ''} ${!readOnly && focused && k === caretCell ? 'caret' : ''}`}>{c.ch.length > 1 ? <>{c.ch.slice(0, -1)}<span className="wg-hang">{c.ch.slice(-1)}</span></> : c.ch}</div>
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
