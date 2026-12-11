// 과거시험 회차: 매주 월요일 0시(한국 시간)에 다음 책문으로 넘어간다.

// 1주차가 시작되는 월요일 0시(한국 시간). 팀원과 시작일 정하면 여기만 바꾸기
export const GWAGEO_START_DATE = '2026-12-07T00:00:00+09:00';

const WEEK_MS = 7 * 24 * 60 * 60 * 1000;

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

/** 이번 주 책문의 순번(0부터). 시작 전이면 0, 마지막 책문 다음 주에는 다시 0부터. */
export function weeklyIndex(total: number, now = Date.now()): number {
  const passed = Math.max(0, Math.floor((now - Date.parse(GWAGEO_START_DATE)) / WEEK_MS));
  return ((readDemoWeek() ?? passed + 1) - 1) % total;
}
