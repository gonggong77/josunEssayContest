// 화면 사이에 넘기는 작성 중 답안(임시저장 포함)과 잠깐 쓰는 값들.
import { isClosed } from './data/gwageoWeek';
import type { InputMethod, Source, Topic, TurnResponse } from './api/types';

export interface Draft {
  source: Source;
  topic: Topic;
  text: string;
  inputMethod: InputMethod;
  categoryName?: string;
  week?: number; // 과거시험 회차(1부터)
  uncertain?: number[]; // OCR에서 자신 없는 글자 위치
  savedAt?: string;
}
const DKEY = 'josun.draft.v1';
export function getDraft(): Draft | null { try { return JSON.parse(localStorage.getItem(DKEY) || 'null'); } catch { return null; } }
export function setDraft(d: Draft) {
  const v = { ...d, savedAt: new Date().toISOString() };
  const all = gwageoDrafts(); // 덮어쓰기 전에 먼저 읽어, 회차 없는 예전 임시저장도 챙긴다
  if (v.source === 'gwageo' && v.week) localStorage.setItem(GDKEY, JSON.stringify({ ...all, [v.week]: v }));
  else localStorage.setItem(GDKEY, JSON.stringify(all));
  localStorage.setItem(DKEY, JSON.stringify(v));
}
/** 제출한 글의 임시저장만 지운다(다른 회차 글은 그대로) */
export function removeDraft(d: Draft) {
  const all = gwageoDrafts();
  if (d.source === 'gwageo' && d.week) delete all[d.week];
  localStorage.setItem(GDKEY, JSON.stringify(all));
  const cur = getDraft();
  if (cur && cur.source === d.source && cur.topic.id === d.topic.id && cur.week === d.week) localStorage.removeItem(DKEY);
}

// 과거시험 임시저장: 회차마다 따로 두고, 마감이 지난 회차의 글은 버린다(DKEY는 지금 열어 둔 글 하나)
const GDKEY = 'josun.gwageo.drafts.v1';
export function gwageoDrafts(): Record<string, Draft> {
  let all: Record<string, Draft> = {};
  try { all = JSON.parse(localStorage.getItem(GDKEY) || '{}'); } catch { /* 깨진 값이면 빈 목록 */ }
  const cur = getDraft();
  if (cur?.source === 'gwageo' && !cur.week) { // 회차별 저장 전에 쓰던 글
    const week = draftWeek(cur);
    all[week] ??= { ...cur, week };
  }
  for (const w of Object.keys(all)) if (isClosed(Number(w))) delete all[w];
  return all;
}
const draftWeek = (d: Draft) => d.week ?? (d.topic as Topic & { round?: number }).round ?? 1;
/** 마감이 지난 회차의 임시저장 글을 지운다. 제출한 답안(이력)은 건드리지 않는다. */
export function purgeClosedDrafts() {
  const saved = localStorage.getItem(GDKEY);
  const left = JSON.stringify(gwageoDrafts());
  if (saved && saved !== left) localStorage.setItem(GDKEY, left);
  const cur = getDraft();
  if (cur?.source === 'gwageo' && isClosed(draftWeek(cur))) localStorage.removeItem(DKEY);
}

// 메모봇 메모: 논제마다 따로 저장하고, 그 논제의 답안을 내면 지운다
const MKEY = 'josun.memos.v2';
localStorage.removeItem('josun.memos.v1'); // 모든 논제의 메모가 섞여 있던 예전 칸
export interface MemoItem { id: string; q: string; a: string; refused: boolean; at: string; source?: string }
/** 메모를 나누는 이름표. 서당은 다른 논제가 같은 id를 다시 쓰기도 해서 논제 글까지 넣는다. */
export const memoKey = (d: Draft) => `${d.source}|${d.topic.id}|${d.topic.text}`;
export const reviseMemoKey = (sessionId: string) => `revise|${sessionId}`;
function allMemos(): Record<string, MemoItem[]> { try { return JSON.parse(localStorage.getItem(MKEY) || '{}'); } catch { return {}; } }
export function getMemos(key: string): MemoItem[] { return allMemos()[key] ?? []; }
export function setMemos(key: string, m: MemoItem[]) { localStorage.setItem(MKEY, JSON.stringify({ ...allMemos(), [key]: m })); }
export function clearMemos(key: string) { const all = allMemos(); delete all[key]; localStorage.setItem(MKEY, JSON.stringify(all)); }

// 서당 세션 첫 턴(평가 직후 훈장님 등장)을 훈장님 화면으로 넘길 때 쓰는 임시 칸
export const handoff: { turn: TurnResponse | null } = { turn: null };

// 과거시험 응시 기록(회차당 1회)
const GKEY = 'josun.gwageo.done.v1';
export function gwageoDone(): Record<string, string> { try { return JSON.parse(localStorage.getItem(GKEY) || '{}'); } catch { return {}; } }
export function markGwageoDone(topicId: string, submissionId: string) { localStorage.setItem(GKEY, JSON.stringify({ ...gwageoDone(), [topicId]: submissionId })); }
