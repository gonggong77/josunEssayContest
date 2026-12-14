// 평가 LLM 목업. 평가JSON예시.json을 바탕으로 논제·답안·분량 점수만 실제 글에 맞춘다.
// 평가 LLM이 붙으면 서버의 POST /submissions 가 진짜 평가 JSON을 돌려주므로 이 파일은 쓰이지 않는다.
import example from '../../data/evalExample.json';
import type { Area, EvalJson, EvalItem, Score } from '../types';
import { scoreLabel } from '../types';
import { getConfig } from '../config';
import { wongojiCount } from '../../components/Wongoji';

export function splitSentences(text: string) {
  return text.split(/(?<=[.!?。])\s+/).map(s => s.trim()).filter(Boolean);
}

function targetLength(topicText: string) {
  const m = topicText.match(/(\d{3,4})\s*자/);
  return m ? Number(m[1]) : 800;
}

function lengthScore(n: number, target: number) {
  const d = Math.abs(n - target) / target;
  return d <= 0.1 ? 3 : d <= 0.2 ? 2 : d <= 0.3 ? 1 : 0;
}

export function mockEvaluate(topic: { id: string; text: string }, text: string, opts: { improveFrom?: EvalJson } = {}): EvalJson {
  const ev = JSON.parse(JSON.stringify(example)) as EvalJson;
  const sentences = splitSentences(text);
  const chars = wongojiCount(text);
  ev.논제 = topic;
  ev.답안 = { text, 글자수: chars, 문장: sentences.map((t, i) => ({ i: i + 1, text: t })) };
  const scenario = getConfig().mockScenario;
  for (const it of ev.항목) {
    if (it.이름 === '분량의 적절성') {
      const target = targetLength(topic.text);
      it.score = lengthScore(chars, target);
      Object.assign(it, { 글자수: chars, 제시분량: target, 차이: Math.round(((chars - target) / target) * 100) / 100 });
    }
    if (scenario === 'many' && it.이름 === '글 구조의 완결성') it.score = 1;
    // 인용이 실제 답안에 없으면 문장 번호로 인용을 채운다
    for (const g of it.근거) {
      if ((!g.인용 || g.인용 === '…') && sentences[g.문장 - 1]) g.인용 = sentences[g.문장 - 1];
    }
  }
  if (!text.trim()) for (const it of ev.항목) it.score = 0;
  if (opts.improveFrom) {
    // 재평가 목업: 지난번 2점 이하 항목을 1점씩 올린다(수업 효과 시연용)
    const prev = Object.fromEntries(opts.improveFrom.항목.map(i => [i.이름, i.score]));
    for (const it of ev.항목) if (prev[it.이름] !== undefined && it.이름 !== '분량의 적절성') it.score = Math.min(3, prev[it.이름] + (prev[it.이름] <= 2 ? 1 : 0));
  }
  recomputeAreas(ev);
  return ev;
}

export function recomputeAreas(ev: EvalJson) {
  const areas: Area[] = ['표현', '구성', '내용'];
  for (const a of areas) {
    const xs = ev.항목.filter(i => i.영역 === a).map(i => i.score);
    ev.영역[a] = { 평균: Math.round((xs.reduce((s, x) => s + x, 0) / Math.max(1, xs.length)) * 100) / 100 };
  }
}

export function toScores(ev: EvalJson): Score[] {
  return ev.항목.map((i: EvalItem) => ({ item: i.이름, area: i.영역, score: i.score, label: scoreLabel(i.score), measured: i.measured }));
}
