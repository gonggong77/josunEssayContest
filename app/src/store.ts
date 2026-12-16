// 화면 사이에 넘기는 작성 중 답안(임시저장 포함)과 잠깐 쓰는 값들.
// 손님(로그인 안 한 서버 모드)은 userStorage()가 sessionStorage라 앱을 끄면 함께 사라진다.
import { isClosed } from './data/gwageoWeek';
import { userStorage } from './api/config';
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
export function getDraft(): Draft | null { try { return JSON.parse(userStorage().getItem(DKEY) || 'null'); } catch { return null; } }
export function setDraft(d: Draft) {
  const v = { ...d, savedAt: new Date().toISOString() };
  const all = gwageoDrafts(); // 덮어쓰기 전에 먼저 읽어, 회차 없는 예전 임시저장도 챙긴다
  if (v.source === 'gwageo' && v.week) userStorage().setItem(GDKEY, JSON.stringify({ ...all, [v.week]: v }));
  else userStorage().setItem(GDKEY, JSON.stringify(all));
  if (v.source === 'seodang') { // 서당 글은 논제마다 따로 남긴다(빈 글은 남기지 않음)
    const sd = seodangDraftMap();
    if (v.text.trim()) sd[v.topic.text] = v; else delete sd[v.topic.text];
    userStorage().setItem(SDKEY, JSON.stringify(sd));
  }
  userStorage().setItem(DKEY, JSON.stringify(v));
}
/** 제출한 글의 임시저장만 지운다(다른 회차 글은 그대로) */
export function removeDraft(d: Draft) {
  const all = gwageoDrafts();
  if (d.source === 'gwageo' && d.week) delete all[d.week];
  userStorage().setItem(GDKEY, JSON.stringify(all));
  if (d.source === 'seodang') removeSeodangDraft(d.topic.text);
  const cur = getDraft();
  if (cur && cur.source === d.source && cur.topic.id === d.topic.id && cur.week === d.week) userStorage().removeItem(DKEY);
}

// 서당 임시저장: 논제 글을 이름표로 논제마다 하나씩. 서당 첫 화면 "쓰던 글 이어 쓰기"에 최근 것부터 보인다. 글을 내면 지운다.
const SDKEY = 'josun.seodang.drafts.v1';
function seodangDraftMap(): Record<string, Draft> {
  let sd: Record<string, Draft> = {};
  try { sd = JSON.parse(userStorage().getItem(SDKEY) || '{}'); } catch { /* 깨진 값이면 빈 목록 */ }
  const cur = getDraft(); // 논제별 저장 전에 쓰던 서당 글 한 편
  if (cur?.source === 'seodang' && cur.text?.trim() && !(cur.topic.text in sd)) sd[cur.topic.text] = cur;
  return sd;
}
/** 쓰다 만 서당 글(최근 저장 순) */
export function seodangDrafts(): Draft[] {
  return Object.values(seodangDraftMap()).filter(d => d.text?.trim()).sort((a, b) => (b.savedAt ?? '').localeCompare(a.savedAt ?? ''));
}
export function removeSeodangDraft(topicText: string) {
  const sd = seodangDraftMap();
  if (topicText in sd) { delete sd[topicText]; userStorage().setItem(SDKEY, JSON.stringify(sd)); }
  const cur = getDraft(); // 지금 열어 둔 칸에 같은 글이 남아 있으면 그것도 비운다(목록에 되살아나지 않게)
  if (cur?.source === 'seodang' && cur.topic.text === topicText) userStorage().removeItem(DKEY);
}

// 과거시험 임시저장: 회차마다 따로 두고, 마감이 지난 회차의 글은 버린다(DKEY는 지금 열어 둔 글 하나)
const GDKEY = 'josun.gwageo.drafts.v1';
export function gwageoDrafts(): Record<string, Draft> {
  let all: Record<string, Draft> = {};
  try { all = JSON.parse(userStorage().getItem(GDKEY) || '{}'); } catch { /* 깨진 값이면 빈 목록 */ }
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
  const saved = userStorage().getItem(GDKEY);
  const left = JSON.stringify(gwageoDrafts());
  if (saved && saved !== left) userStorage().setItem(GDKEY, left);
  const cur = getDraft();
  if (cur?.source === 'gwageo' && isClosed(draftWeek(cur))) userStorage().removeItem(DKEY);
}

// 메모봇 메모: 논제마다 따로 저장하고, 그 논제의 답안을 내면 지운다
const MKEY = 'josun.memos.v2';
localStorage.removeItem('josun.memos.v1'); // 모든 논제의 메모가 섞여 있던 예전 칸
export interface MemoItem { id: string; q: string; a: string; refused: boolean; at: string; source?: string }
/** 메모를 나누는 이름표. 서당은 다른 논제가 같은 id를 다시 쓰기도 해서 논제 글까지 넣는다. */
export const memoKey = (d: Draft) => `${d.source}|${d.topic.id}|${d.topic.text}`;
export const reviseMemoKey = (sessionId: string) => `revise|${sessionId}`;
function allMemos(): Record<string, MemoItem[]> { try { return JSON.parse(userStorage().getItem(MKEY) || '{}'); } catch { return {}; } }
export function getMemos(key: string): MemoItem[] { return allMemos()[key] ?? []; }
export function setMemos(key: string, m: MemoItem[]) { userStorage().setItem(MKEY, JSON.stringify({ ...allMemos(), [key]: m })); }
export function clearMemos(key: string) { const all = allMemos(); delete all[key]; userStorage().setItem(MKEY, JSON.stringify(all)); }

// 서당 세션 첫 턴(평가 직후 훈장님 등장)을 훈장님 화면으로 넘길 때 쓰는 임시 칸
export const handoff: { turn: TurnResponse | null } = { turn: null };

// 과거시험 응시 기록(회차당 1회)
const GKEY = 'josun.gwageo.done.v1';
export function gwageoDone(): Record<string, string> { try { return JSON.parse(userStorage().getItem(GKEY) || '{}'); } catch { return {}; } }
export function markGwageoDone(topicId: string, submissionId: string) { userStorage().setItem(GKEY, JSON.stringify({ ...gwageoDone(), [topicId]: submissionId })); }
