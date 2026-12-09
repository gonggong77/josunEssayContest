// 화면 사이에 넘기는 작성 중 답안(임시저장 포함)과 잠깐 쓰는 값들.
import type { InputMethod, Source, Topic, TurnResponse } from './api/types';

export interface Draft {
  source: Source;
  topic: Topic;
  text: string;
  inputMethod: InputMethod;
  categoryName?: string;
  uncertain?: number[]; // OCR에서 자신 없는 글자 위치
  savedAt?: string;
}
const DKEY = 'josun.draft.v1';
export function getDraft(): Draft | null { try { return JSON.parse(localStorage.getItem(DKEY) || 'null'); } catch { return null; } }
export function setDraft(d: Draft | null) { if (d) localStorage.setItem(DKEY, JSON.stringify({ ...d, savedAt: new Date().toISOString() })); else localStorage.removeItem(DKEY); }

// 메모봇 메모: 답안 작성이 끝나면(제출) 지운다
const MKEY = 'josun.memos.v1';
export interface MemoItem { id: string; q: string; a: string; refused: boolean; at: string }
export function getMemos(): MemoItem[] { try { return JSON.parse(localStorage.getItem(MKEY) || '[]'); } catch { return []; } }
export function setMemos(m: MemoItem[]) { localStorage.setItem(MKEY, JSON.stringify(m)); }
export function clearMemos() { localStorage.removeItem(MKEY); }

// 서당 세션 첫 턴(평가 직후 훈장님 등장)을 훈장님 화면으로 넘길 때 쓰는 임시 칸
export const handoff: { turn: TurnResponse | null } = { turn: null };

// 과거시험 응시 기록(회차당 1회)
const GKEY = 'josun.gwageo.done.v1';
export function gwageoDone(): Record<string, string> { try { return JSON.parse(localStorage.getItem(GKEY) || '{}'); } catch { return {}; } }
export function markGwageoDone(topicId: string, submissionId: string) { localStorage.setItem(GKEY, JSON.stringify({ ...gwageoDone(), [topicId]: submissionId })); }
