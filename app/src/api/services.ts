// 훈장님 서버 밖의 기능들: 문제생성 LLM, 메모봇, OCR, 상위 %·등급.
// 지금은 모두 교체 가능한 목업이다. 팀원 코드가 생기면 각 함수 안만 바꾸면 화면은 그대로 쓴다.
import { CHIPS, NEWS_TOPICS, TOPIC_POOL, SAMPLE_ESSAY, type CategoryId } from '../data/sample';
import type { EvalJson, Topic } from './types';

const wait = (ms: number) => new Promise(r => setTimeout(r, ms));

// ---------- 문제생성 LLM (멀티턴, 논제 5개 추천) ----------
export interface TopicReply { text: string; topics: Topic[] }
const prefs: string[] = []; // 카테고리 간 공유되는 선호(멀티턴 메모리 목업)

export async function recommendTopics(category: CategoryId, userText: string, round: number): Promise<TopicReply> {
  await wait(700);
  if (/쉬운|쉽게/.test(userText) && !prefs.includes('쉬운 논제')) prefs.push('쉬운 논제');
  const pool = TOPIC_POOL[category];
  const start = (round * 5) % pool.length;
  let list = Array.from({ length: 5 }, (_, i) => pool[(start + i) % pool.length]);
  const news = userText === CHIPS[category][0] || /뉴스|요즘|최근|최신/.test(userText);
  if (news) list = [NEWS_TOPICS[category], ...list.slice(0, 4)];
  const remember = prefs.length ? ` (기억해 둔 선호: ${prefs.join(', ')})` : '';
  return {
    text: news
      ? `최신 소식을 살펴 논제를 지어 보았습니다. 마음에 드는 논제를 골라 보세요.${remember}`
      : `이런 논제는 어떨까요? 마음에 드는 것을 고르거나, 다시 추천해 달라고 해 주세요.${remember}`,
    topics: list.map((t, i) => ({ id: `${category}-${round}-${i}`, text: t, category, length: Number(t.match(/(\d{3,4})자/)?.[1] ?? 800) })),
  };
}

// ---------- 메모봇 (싱글턴: 질문 1회·답변 1회) ----------
export interface Memo { id: string; q: string; a: string; refused: boolean }
const FACTS: Record<string, string> = {
  '세종': '세종(1397~1450)은 조선 제4대 임금으로, 훈민정음을 만들고 집현전을 키웠습니다.',
  '집현전': '집현전은 세종 때 학문 연구를 맡은 기관으로, 훈민정음 창제와 여러 책 편찬에 참여했습니다.',
  '책문': '책문은 조선 과거시험 대과의 마지막 단계에서 임금이 직접 낸 정책 논술 문제입니다.',
  '알파고': '알파고는 구글 딥마인드가 만든 바둑 인공지능으로, 2016년 이세돌 9단과의 대국에서 4승 1패를 거두었습니다.',
  '튜링': '앨런 튜링(1912~1954)은 영국의 수학자로, 컴퓨터 과학과 인공지능의 기초를 놓았습니다.',
  '챗지피티': 'ChatGPT는 OpenAI가 2022년 11월 공개한 대화형 인공지능 서비스입니다.',
};
export async function askMemo(q: string): Promise<Memo> {
  await wait(500);
  const id = `memo_${Date.now()}`;
  if (/(구조|서론|본론|결론|문단|어떻게 써|쓰는 법|작성법|첫 문장|마무리|맞춤법|띄어쓰기)/.test(q))
    return { id, q, a: '글쓰기 방법이나 답안 품질에 관한 질문은 도와드릴 수 없어요. 그 부분은 스스로 고민해 보세요!', refused: true };
  const hit = Object.keys(FACTS).find(k => q.includes(k));
  if (hit) return { id, q, a: FACTS[hit], refused: false };
  if (/(뜻|의미|무슨 말)/.test(q))
    return { id, q, a: '고유명사가 아닌 낱말의 뜻은 알려 드릴 수 없어요. 사전을 찾아보며 익혀 보세요.', refused: true };
  return { id, q, a: '(목업) 메모봇 서버가 연결되면 이 배경지식 질문에 답합니다. 지금은 세종·집현전·책문·알파고·튜링·챗지피티만 답할 수 있어요.', refused: false };
}

// ---------- OCR (원고지·논술시험지 사진 → 글) ----------
export interface OcrResult { text: string; uncertain: number[] } // uncertain = 자신 없는 글자 위치(공백 포함 인덱스)
export async function runOcr(_file: File): Promise<OcrResult> {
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
