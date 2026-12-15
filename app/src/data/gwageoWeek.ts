// 과거시험 회차: 매주 월요일 0시(한국 시간)에 다음 책문으로 넘어가고, 그 회차는 일요일 23:59에 마감한다.
import { useEffect, useState } from 'react';

// 1주차가 시작되는 월요일 0시(한국 시간). 그 전에는 1회를 미리 보여 준다(마감은 1주차 일요일). 팀원과 시작일 정하면 여기만 바꾸기
export const GWAGEO_START_DATE = '2026-12-14T00:00:00+09:00';

const DAY_MS = 24 * 60 * 60 * 1000;
const WEEK_MS = 7 * DAY_MS;

// 시연용: 주소에 ?week=5 를 붙이면 그 회차를 보여 준다(/?week=5, /#/?week=5 둘 다).
// 인트로·화면 이동으로 주소가 바뀌어도 유지되게 앱이 떠 있는 동안 기억한다.
let demoWeek: number | null = null;
function readDemoWeek(): number | null {
  const hashQuery = window.location.hash.split('?')[1] ?? '';
  const v = new URLSearchParams(hashQuery).get('week') ?? new URLSearchParams(window.location.search).get('week');
  if (v && /^[1-9]\d{0,3}$/.test(v)) demoWeek = Number(v);
  return demoWeek;
}
readDemoWeek();

/** 보여 줄 회차(1부터, 72가 넘어도 계속 커짐). 시작 전이면 1. */
export function currentWeek(now: number): number {
  return readDemoWeek() ?? Math.max(1, Math.floor((now - Date.parse(GWAGEO_START_DATE)) / WEEK_MS) + 1);
}

/** 제출 시각이 속한 회차(1부터). 회차마다 마감 전에 한 번만 내므로 제출 시각으로 회차가 정해진다. */
export const weekOf = (submittedAt: string) => Math.max(1, Math.floor((Date.parse(submittedAt) - Date.parse(GWAGEO_START_DATE)) / WEEK_MS) + 1);

/** 그 회차의 책문 순번(0부터). 마지막 책문 다음 주에는 다시 0부터. */
export const weekIndex = (week: number, total: number) => (week - 1) % total;

// 마감 시각: 그 회차 일요일이 끝나는 순간(= 다음 월요일 0시)
const deadline = (week: number) => Date.parse(GWAGEO_START_DATE) + week * WEEK_MS;

export const isClosed = (week: number, now = Date.now()) => now >= deadline(week);

/** 마감까지 남은 날: 월 6 … 토 1, 일 0. 지났으면 음수. */
export const daysLeft = (week: number, now: number) => Math.floor((deadline(week) - 1 - now) / DAY_MS);

/** 마감 표시: 월 D-6 … 토 D-1, 일 D-DAY. 지났으면 '마감'. */
export function deadlineLabel(week: number, now: number): string {
  if (isClosed(week, now)) return '마감';
  const days = daysLeft(week, now);
  return days === 0 ? '마감 D-DAY' : `마감 D-${days}`;
}

/** 책문 글을 [제시문]과 [문제]로 나눈다. 표시가 없으면 전부 문제로 본다. */
export function splitChaekmun(text: string): { passage: string; question: string } {
  const m = text.match(/\[제시문\]\s*([\s\S]*?)\s*\[문제\]\s*([\s\S]*)/);
  return m ? { passage: m[1].trim(), question: m[2].trim() } : { passage: '', question: text.trim() };
}

const HANJA_DIGIT = '〇一二三四五六七八九';
/** 회차 한자 숫자(현수막용): 1 → 一, 10 → 十, 23 → 二十三, 72 → 七十二, 105 → 百五 (72회를 넘겨 계속 커져도 되게 백 자리까지) */
export function hanjaNum(n: number): string {
  const unit = (d: number, u: string) => (d ? (d > 1 ? HANJA_DIGIT[d] : '') + u : '');
  return unit(Math.floor(n / 100) % 10, '百') + unit(Math.floor(n / 10) % 10, '十') + (n % 10 ? HANJA_DIGIT[n % 10] : '');
}

/** 화면을 켜 둔 채 자정·마감을 넘겨도 바뀌게, 10초마다 갱신되는 현재 시각 */
export function useNow(): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => { const t = setInterval(() => setNow(Date.now()), 10000); return () => clearInterval(t); }, []);
  return now;
}
