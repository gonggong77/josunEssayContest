// 훈장님 서버 밖의 기능들: 문제생성 LLM, 메모봇, OCR, 상위 %·등급.
// 문제생성·메모봇·OCR은 [설정]이 서버 모드면 AI 서버(hayoung/server, README의 API)를 부르고, 아니면 아래 목업 그대로.
import { CATEGORIES, CHIPS, NEWS_TOPICS, TOPIC_POOL, SAMPLE_ESSAY, type CategoryId } from '../data/sample';
import type { EvalJson, Topic } from './types';
import { getConfig } from './config';
import { ApiError } from './http';

const wait = (ms: number) => new Promise(r => setTimeout(r, ms));
const useServer = () => getConfig().mode === 'server';

// AI 서버 호출(JSON). 오류 문구는 서버의 detail을 그대로 쓴다.
async function ai<T>(method: string, path: string, body?: unknown, timeoutMs = 120000): Promise<T> {
  const base = getConfig().aiServerUrl.replace(/\/+$/, '');
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(base + path, {
      method,
      headers: body ? { 'Content-Type': 'application/json' } : undefined,
      body: body ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
    const data = await res.json().catch(() => ({}));
    const detail = (data as { detail?: unknown }).detail;
    if (!res.ok) throw new ApiError(res.status, typeof detail === 'string' ? detail : `AI 서버 오류 (${res.status})`);
    return data as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if ((e as Error).name === 'AbortError') throw new ApiError(0, 'AI 서버 응답이 너무 늦습니다. 잠시 뒤 다시 시도해 주세요.');
    throw new ApiError(0, 'AI 서버에 연결할 수 없습니다. [설정]에서 AI 서버 주소를 확인하거나 목업 모드로 바꿔 주세요.');
  } finally { clearTimeout(t); }
}

export async function aiHealth(): Promise<{ ok: boolean; models: Record<string, { loaded: boolean }> }> {
  return ai('GET', '/health', undefined, 5000);
}

// ---------- 문제생성 LLM (멀티턴, 논제 2개 추천) ----------
export interface NewsSource { title: string; press: string; date: string; url: string }
export interface TopicReply {
  text: string;
  topics: Topic[];
  memory?: string;          // "기억해요 · …"로 보여 줄 문구(앞 대화에서 이어받은 것)
  news?: boolean;           // 뉴스를 찾아 만든 논제인지
  sources?: NewsSource[];   // 논제를 만든 기사(언론사·날짜·링크)
  category?: CategoryId;    // 요청에 맞춰 카테고리가 바뀐 경우 바뀐 카테고리
}
const prefs: string[] = []; // 카테고리 간 공유되는 선호(멀티턴 메모리 목업)
const DEFAULT_REPLY = '이런 논제는 어떨까요?';

interface QGResponse {
  category: string; category_changed: boolean; message: string;
  topics: { question: string; instruction: string }[];
  news_sources: NewsSource[];
}

export async function recommendTopics(category: CategoryId, userText: string, round: number): Promise<TopicReply> {
  if (useServer()) {
    const name = CATEGORIES.find(c => c.id === category)!.name; // 서버에는 한글 이름으로 보낸다
    const r = await ai<QGResponse>('POST', '/qg/recommend', { student_id: getConfig().studentId, category: name, text: userText });
    const cat = (CATEGORIES.find(c => c.name === r.category)?.id ?? category) as CategoryId;
    // 서버 message 앞의 "기억해요: …." 부분은 기억 문구로 따로 보여 준다
    const m = (r.message || '').match(/^기억해요: ([^.]*)\.?\s*(.*)$/s);
    const text = (m ? m[2] : r.message || '').trim() || DEFAULT_REPLY;
    return {
      text,
      memory: m?.[1],
      topics: r.topics.map((t, i) => ({ id: `${cat}-${Date.now()}-${i}`, text: t.question, category: cat, length: 800 })),
      news: r.news_sources.length > 0,
      sources: r.news_sources,
      category: r.category_changed ? cat : undefined,
    };
  }
  await wait(700);
  if (/쉬운|쉽게/.test(userText) && !prefs.includes('쉬운 논제')) prefs.push('쉬운 논제');
  const pool = TOPIC_POOL[category];
  const start = (round * 2) % pool.length;
  let list = Array.from({ length: 2 }, (_, i) => pool[(start + i) % pool.length]);
  const news = userText === CHIPS[category][0] || /뉴스|요즘|최근|최신/.test(userText);
  if (news) list = [NEWS_TOPICS[category], list[0]];
  return {
    text: news
      ? '최신 소식을 살펴 논제를 지어 보았습니다. 마음에 드는 논제를 골라 보세요.'
      : '이런 논제는 어떨까요? 마음에 드는 것을 고르거나, 다시 추천해 달라고 해 주세요.',
    memory: prefs.length ? prefs.join(', ') : undefined,
    news,
    topics: list.map((t, i) => ({ id: `${category}-${round}-${i}`, text: t, category, length: Number(t.match(/(\d{3,4})자/)?.[1] ?? 800) })),
  };
}

// ---------- 메모봇 (싱글턴: 질문 1회·답변 1회, 과거시험 5회 제한) ----------
export type MemoMode = 'gwageo' | 'seodang';
export interface Memo {
  id: string; q: string; a: string; refused: boolean;
  keep: boolean;               // 메모로 저장할 답인지(거절·못 찾음은 저장 안 함)
  remaining: number | null;    // 남은 질문 횟수(서당은 null = 제한 없음)
}
export const MEMO_LIMIT = 5;
export const MEMO_LIMIT_MSG = '이번 과거시험에서는 메모봇에게 5번까지 물어볼 수 있어요. 질문을 다 썼어요.';
const NOT_FOUND = '확실한 정보를 찾지 못했어요.';

// 답안(초안) 하나에 메모봇 세션 하나: 같은 답안 화면에 다시 들어와도 같은 id → 서버가 횟수를 이어서 센다.
export function memoSessionId(source: string, topicId: string) {
  return `${getConfig().studentId}:${source}:${topicId}`;
}

// 목업 세션(서버와 같은 규칙: 같은 세션을 다시 시작해도 횟수 유지, 제출하면 삭제)
const MOCK_KEY = 'josun.memo.sessions.v1';
type MockSessions = Record<string, { mode: MemoMode; count: number }>;
const mockSessions = (): MockSessions => { try { return JSON.parse(localStorage.getItem(MOCK_KEY) || '{}'); } catch { return {}; } };
const saveMock = (s: MockSessions) => localStorage.setItem(MOCK_KEY, JSON.stringify(s));
const mockRemaining = (s?: { mode: MemoMode; count: number }) => (!s || s.mode !== 'gwageo' ? null : Math.max(0, MEMO_LIMIT - s.count));

export async function startMemo(sessionId: string, mode: MemoMode, problem: string): Promise<{ remaining: number | null }> {
  if (useServer()) {
    const r = await ai<{ ok: boolean; remaining: number | null }>('POST', '/memo/sessions', { session_id: sessionId, mode, problem });
    return { remaining: r.remaining };
  }
  const all = mockSessions();
  if (!all[sessionId]) { all[sessionId] = { mode, count: 0 }; saveMock(all); }
  return { remaining: mockRemaining(all[sessionId]) };
}

export async function submitMemo(sessionId: string): Promise<void> {
  if (useServer()) { await ai('POST', `/memo/sessions/${encodeURIComponent(sessionId)}/submit`); return; }
  const all = mockSessions();
  delete all[sessionId];
  saveMock(all);
}

const FACTS: Record<string, string> = {
  '세종': '세종(1397~1450)은 조선 제4대 임금으로, 훈민정음을 만들고 집현전을 키웠습니다.',
  '집현전': '집현전은 세종 때 학문 연구를 맡은 기관으로, 훈민정음 창제와 여러 책 편찬에 참여했습니다.',
  '책문': '책문은 조선 과거시험 대과의 마지막 단계에서 임금이 직접 낸 정책 논술 문제입니다.',
  '알파고': '알파고는 구글 딥마인드가 만든 바둑 인공지능으로, 2016년 이세돌 9단과의 대국에서 4승 1패를 거두었습니다.',
  '튜링': '앨런 튜링(1912~1954)은 영국의 수학자로, 컴퓨터 과학과 인공지능의 기초를 놓았습니다.',
  '챗지피티': 'ChatGPT는 OpenAI가 2022년 11월 공개한 대화형 인공지능 서비스입니다.',
};
function mockAnswer(q: string): { a: string; refused: boolean } {
  if (/(구조|서론|본론|결론|문단|어떻게 써|쓰는 법|작성법|첫 문장|마무리|맞춤법|띄어쓰기)/.test(q))
    return { a: '글쓰기 방법이나 답안 품질에 관한 질문은 도와드릴 수 없어요. 그 부분은 스스로 고민해 보세요!', refused: true };
  const hit = Object.keys(FACTS).find(k => q.includes(k));
  if (hit) return { a: FACTS[hit], refused: false };
  if (/(뜻|의미|무슨 말)/.test(q))
    return { a: '고유명사가 아닌 낱말의 뜻은 알려 드릴 수 없어요. 사전을 찾아보며 익혀 보세요.', refused: true };
  return { a: '(목업) 메모봇 서버가 연결되면 이 배경지식 질문에 답합니다. 지금은 세종·집현전·책문·알파고·튜링·챗지피티만 답할 수 있어요.', refused: false };
}

export async function askMemo(sessionId: string, q: string): Promise<Memo> {
  const id = `memo_${Date.now()}`;
  if (useServer()) {
    const r = await ai<{ type: string; text: string; remaining: number | null; message?: string }>(
      'POST', `/memo/sessions/${encodeURIComponent(sessionId)}/ask`, { question: q });
    if (r.type === 'answer') return { id, q, a: r.text, refused: false, keep: true, remaining: r.remaining };
    if (r.type === 'not_found') return { id, q, a: NOT_FOUND, refused: false, keep: false, remaining: r.remaining };
    return { id, q, a: r.text ?? r.message ?? '', refused: true, keep: false, remaining: r.remaining }; // refuse · limit
  }
  await wait(500);
  const all = mockSessions();
  const s = all[sessionId] ?? (all[sessionId] = { mode: 'seodang', count: 0 }); // 세션이 없으면 서당으로 시작(서버와 같음)
  if (s.mode === 'gwageo' && s.count >= MEMO_LIMIT) return { id, q, a: MEMO_LIMIT_MSG, refused: true, keep: false, remaining: 0 };
  s.count += 1;
  saveMock(all);
  const r = mockAnswer(q);
  return { id, q, ...r, keep: !r.refused, remaining: mockRemaining(s) };
}

// ---------- OCR (손글씨 답안 사진 → 글) ----------
export interface OcrResult { text: string; uncertain: number[] } // uncertain = 자신 없는 글자 위치(공백 포함 인덱스)

// 사진을 긴 변 2000px 이하 JPEG(data URL)로 줄인다. 휴대폰 사진의 회전 정보는 브라우저가 반영한다.
async function shrinkToJpeg(file: File, maxSide = 2000): Promise<string> {
  const url = URL.createObjectURL(file);
  try {
    const img = await new Promise<HTMLImageElement>((ok, bad) => {
      const el = new Image();
      el.onload = () => ok(el);
      el.onerror = () => bad(new Error('사진 파일을 열 수 없어요. 다른 사진을 올려 주세요.'));
      el.src = url;
    });
    const s = Math.min(1, maxSide / Math.max(img.naturalWidth, img.naturalHeight));
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(img.naturalWidth * s);
    canvas.height = Math.round(img.naturalHeight * s);
    canvas.getContext('2d')!.drawImage(img, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.9);
  } finally { URL.revokeObjectURL(url); }
}

export async function runOcr(file: File, topicText?: string): Promise<OcrResult> {
  if (useServer()) {
    const image_b64 = await shrinkToJpeg(file);
    const r = await ai<{ status: string; text: string; errors: { message: string }[] }>(
      'POST', '/ocr', topicText ? { image_b64, topic_text: topicText } : { image_b64 }, 180000);
    if (r.status === 'error') throw new Error(r.errors[0]?.message ?? '글자를 읽지 못했어요. 다시 찍어 주세요.');
    return { text: r.text, uncertain: [] };
  }
  await wait(1500);
  const text = SAMPLE_ESSAY;
  const uncertain: number[] = [];
  for (const w of ['해결할수', '올렸다', '되어진다']) { const i = text.indexOf(w); if (i >= 0) uncertain.push(i + 1); }
  return { text, uncertain };
}

// ---------- 상위 %·등급 (같은 논제 응시자 분포 기준) ----------
export const GRADES = ['장원', '아원', '탐화', '급제자', '유생', '응시생'] as const;
export interface Ranking {
  examinees: number;
  parts: { name: '표현' | '구성' | '내용' | '전반'; top: number; comment: string }[];
  grade: (typeof GRADES)[number];
}
function topPercent(avg: number) {
  // 목업 분포: 평균 3점이면 상위 0.1%, 0점이면 상위 99%
  const p = 100 * Math.pow(1 - avg / 3, 1.6);
  return Math.max(0.1, Math.min(99, Math.round(p * 10) / 10));
}
export function gradeOf(top: number): Ranking['grade'] {
  // Figma 등급 안내 기준: 장원 0.1% · 아원 1% · 탐화 5% · 급제자 20% · 유생 50% · 그 외 응시생
  if (top <= 0.1) return '장원';
  if (top <= 1) return '아원';
  if (top <= 5) return '탐화';
  if (top <= 20) return '급제자';
  if (top <= 50) return '유생';
  return '응시생';
}
export function rankingOf(ev: EvalJson): Ranking {
  const a = ev.영역;
  const all = ev.항목.reduce((s, i) => s + i.score, 0) / ev.항목.length;
  const parts: Ranking['parts'] = [
    { name: '표현', top: topPercent(a.표현.평균), comment: ev.한줄평.표현 },
    { name: '구성', top: topPercent(a.구성.평균), comment: ev.한줄평.구성 },
    { name: '내용', top: topPercent(a.내용.평균), comment: ev.한줄평.내용 },
    { name: '전반', top: topPercent(all), comment: ev.한줄평.전반 },
  ];
  return { examinees: 1284, parts, grade: gradeOf(parts[3].top) };
}

export const GRADE_INFO: Record<(typeof GRADES)[number], { seal: string; range: string; desc: string }> = {
  장원: { seal: '壯元', range: '상위 0.1% 이내', desc: '이번 회차 최고의 답안' },
  아원: { seal: '亞元', range: '상위 1% 이내', desc: '장원 다음가는 빼어난 답안' },
  탐화: { seal: '探花', range: '상위 5% 이내', desc: '꽃을 찾아 올릴 만한 답안' },
  급제자: { seal: '及第', range: '상위 20% 이내', desc: '과거에 급제한 답안' },
  유생: { seal: '儒生', range: '상위 50% 이내', desc: '꾸준히 학업에 정진하는 단계' },
  응시생: { seal: '應試', range: '그 외', desc: '시험에 응한 첫걸음' },
};
