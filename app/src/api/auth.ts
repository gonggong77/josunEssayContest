// 로그인(아이디·비밀번호). 토큰은 휴대폰에 저장하고, 로그인한 계정의 student_id·이름을 설정에 넣어 기존 화면이 그대로 쓴다.
import { call } from './http';
import { getConfig, setConfig } from './config';

export interface Auth { token: string; student_id: string; display_name: string; username: string }
const KEY = 'josun.auth.v1';

export function getAuth(): Auth | null {
  try { return JSON.parse(localStorage.getItem(KEY) || 'null'); } catch { return null; }
}
/** 서버 모드인데 로그인 안 했으면 true(휴대폰 목업 모드는 로그인 없이 쓴다) */
export const needLogin = () => getConfig().mode === 'server' && !getAuth();

function save(username: string, r: Omit<Auth, 'username'>) {
  localStorage.setItem(KEY, JSON.stringify({ ...r, username }));
  setConfig({ studentId: r.student_id, studentName: r.display_name });
}
export async function login(username: string, password: string) {
  save(username, await call<Omit<Auth, 'username'>>('POST', '/auth/login', { username, password }));
}
export async function signup(username: string, password: string, display_name: string) {
  save(username, await call<Omit<Auth, 'username'>>('POST', '/auth/signup', { username, password, display_name }));
}
export function logout() { localStorage.removeItem(KEY); }

// ---------- 다른 사람의 과거시험 답안(마감된 회차만) ----------
export interface OtherCard {
  submission_id: string; display_name: string; text_preview: string; avg: number;
  area_avg: Record<'표현' | '구성' | '내용', number>; likes: number; liked: boolean; mine: boolean;
}
export interface OtherAnswer extends OtherCard { week: number; topic_text: string; text: string; comments: Record<string, string> }

export const otherAnswers = (week: number) => call<{ week: number; closed: boolean; answers: OtherCard[] }>('GET', `/gwageo/answers?week=${week}`);
export const otherAnswer = (id: string) => call<OtherAnswer>('GET', `/gwageo/answers/${id}`);
export const toggleLike = (id: string) => call<{ likes: number; liked: boolean }>('POST', `/gwageo/answers/${id}/like`);
