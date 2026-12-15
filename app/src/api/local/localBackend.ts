// 서버 없이 휴대폰 안에서 도는 목업 백엔드. 훈장님 서버 API v1과 같은 모양을 돌려준다.
// 훈장님 대화는 정해진 대본(규칙)으로 흉내 낸다. 실제 시연은 서버 모드(훈장님 에이전트)로 한다.
import type { Backend } from '../backend';
import type {
  ActionResponse, ChatMessage, EvalJson, LessonPlanEntry, Phase, Score, Speaker, SubmissionDetail, SubmissionSummary, TurnResponse, UiState,
} from '../types';
import { scoreLabel } from '../types';
import { mockEvaluate, toScores, splitSentences } from './evaluator';
import { LessonSession, LessonError, type AnswerKey } from './diagram';
import { SAMPLE_ANSWER_KEY, SAMPLE_ESSAY } from '../../data/sample';
import { getConfig } from '../config';

const wait = (ms: number) => new Promise(r => setTimeout(r, ms));
const now = () => new Date().toISOString();
const NAMES: Record<Speaker, string> = { hunjang: '훈장님', expression: '주시경 선생', structure: '정약용 선생', manuscript: '원고지 스승', student: '나' };
const EXPR = ['문법의 정확성', '단어 사용의 적절성'];
const STRUCT = ['문단 내 구조의 적절성', '글 구조의 완결성'];

// ---------------- 저장소 ----------------
const SUB_KEY = 'josun.local.submissions.v1';
const SES_KEY = 'josun.local.sessions.v1';
function load<T>(k: string, d: T): T { try { return JSON.parse(localStorage.getItem(k) || '') as T; } catch { return d; } }
function save(k: string, v: unknown) { localStorage.setItem(k, JSON.stringify(v)); }
const subs = () => load<SubmissionDetail[]>(SUB_KEY, []);
function areaAvg(ev: EvalJson) { return { 표현: ev.영역.표현.평균, 구성: ev.영역.구성.평균, 내용: ev.영역.내용.평균 }; }

interface Step { lesson: number; idx: number }
interface LocalSession {
  session_id: string;
  submission_id: string;
  phase: Phase;
  persona: Speaker;
  messages: ChatMessage[];
  ui: UiState;
  lesson_plan: TurnResponse['lesson_plan'];
  scores: Score[];
  step: Step | null; // 진행 중인 수업과 그 안의 단계
  created_at: string;
}
const sessions = () => load<Record<string, LocalSession>>(SES_KEY, {});
function putSession(s: LocalSession) { const all = sessions(); all[s.session_id] = s; save(SES_KEY, all); }

const lessons = new Map<string, { session_id: string; ls: LessonSession }>();
let msgSeq = Date.now() % 100000;

function msg(speaker: Speaker, text: string): ChatMessage {
  return { id: `m_${++msgSeq}`, speaker, speaker_name: NAMES[speaker], text, ts: now() };
}
function turn(s: LocalSession, fresh: ChatMessage[]): TurnResponse {
  return { session_id: s.session_id, phase: s.phase, persona: s.persona, messages: fresh, ui: s.ui, lesson_plan: s.lesson_plan, scores: s.scores };
}
function getSub(id: string) {
  const d = subs().find(x => x.submission_id === id);
  if (!d) throw new Error('답안을 찾을 수 없습니다.');
  return d;
}

// ---------------- 도식 정답지 (훈장님이 만드는 것의 목업) ----------------
function answerKeyFor(text: string, topic: string): AnswerKey {
  if (text.trim() === SAMPLE_ESSAY.trim()) return SAMPLE_ANSWER_KEY;
  // 내 글로 만드는 간단한 주장·논증형 정답지(입장 1 + 근거 2 + 뒷받침 1 + 결론 1). 서버는 Claude가 정답지를 만든다.
  const ss = splitSentences(text).map(s => s.replace(/[.!?]$/, ''));
  const used = new Set<string>();
  const short = (s: string, n = 24) => {
    let t = s.length > n ? s.slice(0, n) + '…' : s;
    while (used.has(t)) t += ' ';   // 글귀는 서로 달라야 한다
    used.add(t);
    return t;
  };
  const stanceI = Math.max(0, ss.findIndex(s => /생각한다|해야 한다|해야한다|필요하다|옳다/.test(s)));
  const lastI = ss.length - 1;
  const rest = ss.map((s, i) => ({ s, i })).filter(x => x.i !== stanceI && x.i !== lastI);
  const nodes: AnswerKey['nodes'] = [{ id: 'n1', role: 'stance', text: short(ss[stanceI] || topic.replace(/\(.*?\)/g, '').trim() || '나의 입장'), missing: false }];
  const edges: AnswerKey['edges'] = [];
  rest.slice(0, 2).forEach((x, k) => { nodes.push({ id: `r${k + 1}`, role: 'reason', text: short(x.s), missing: false }); edges.push({ from: `r${k + 1}`, to: 'n1' }); });
  if (rest[2] && nodes.length > 1) { nodes.push({ id: 's1', role: 'support', text: short(rest[2].s), missing: false }); edges.push({ from: 's1', to: 'r1' }); }
  if (lastI > 0 && lastI !== stanceI) nodes.push({ id: 'z', role: 'conclusion', text: short(ss[lastI]), missing: false });
  else nodes.push({ id: 'z', role: 'conclusion', text: '', missing: true });
  if (nodes.filter(n => !n.missing).length < 2) nodes.push({ id: 'r1', role: 'reason', text: short('근거가 될 문장'), missing: false });
  return { version: 'six-type-v1', topic, type: 'argument', type_label: '주장·논증형', relation: '해당 없음', nodes, edges };
}

// ---------------- 훈장님 대본 ----------------
function planFor(items: string[]): LessonPlanEntry[] {
  const out: LessonPlanEntry[] = [];
  const e = items.filter(i => EXPR.includes(i)), st = items.filter(i => STRUCT.includes(i)), h = items.filter(i => !EXPR.includes(i) && !STRUCT.includes(i));
  if (e.length) out.push({ lesson_id: 'L1', teacher: 'expression', teacher_name: NAMES.expression, items: e, status: 'pending' });
  if (st.length) out.push({ lesson_id: 'L2', teacher: 'structure', teacher_name: NAMES.structure, items: st, status: 'pending' });
  h.forEach((it, k) => out.push({ lesson_id: `L${3 + k}`, teacher: 'hunjang', teacher_name: NAMES.hunjang, items: [it], status: 'pending' }));
  return out;
}

const ITEM_HINT: Record<string, string> = {
  '문장 표현의 적절성': '문장 구조를 고르게 바꾸어 쓰고, 문장 길이를 알맞게 맞추는 것',
  '구조의 일관성': '접속어로 문장과 문장을 자연스럽게 잇는 것',
  '분량의 적절성': '논제가 요구한 분량에 맞추어 쓰는 것',
  '주제의 명료성': '주제를 또렷이 밝히고 글 전체가 그 주제를 향하게 하는 것',
  '설명의 구체성': '설명을 구체적인 예와 근거로 채우는 것',
  '사고의 창의성': '남다른 통찰과 새로운 관점을 보여 주는 것',
  '프롬프트 독해력': '논제가 묻는 것을 빠짐없이 정확히 답하는 것',
};

function evidenceFor(ev: EvalJson, items: string[]) {
  return ev.항목.filter(i => items.includes(i.이름)).flatMap(i => i.근거.filter(g => g.문장 > 0).map(g => ({ item: i.이름, g })));
}

function startLesson(s: LocalSession, ev: EvalJson, essay: string, topic: string): ChatMessage[] {
  const plan = s.lesson_plan!.lessons;
  const li = plan.findIndex(l => l.status === 'pending');
  if (li < 0) return finishAll(s);
  const L = plan[li];
  L.status = 'active';
  s.step = { lesson: li, idx: 0 };
  const out: ChatMessage[] = [];
  if (L.teacher === 'expression') {
    out.push(msg('hunjang', `먼저 ${L.items.join('·')}부터 다듬어 보세. 낱말과 맞춤법은 주시경 선생께서 잘 아시니 모셔 왔네.`));
    out.push(msg('expression', '나는 주시경이오. 자네 글에서 낱말과 맞춤법이 어긋난 곳을 함께 짚어 보겠소.'));
    out.push(...expressionStep(s, ev));
    s.persona = 'expression';
  } else if (L.teacher === 'structure') {
    out.push(msg('hunjang', '이번에는 글의 짜임을 보세. 구성을 가르치는 정약용 선생을 모셨네.'));
    out.push(msg('structure', '처음 뵙겠소, 정약용이라 하오. 그대 글의 짜임을 칸과 화살표로 옮겨 함께 살펴봅시다. 버튼을 눌러 도식 수업을 시작하시오.'));
    const lid = `g_${Math.random().toString(36).slice(2, 6)}`;
    lessons.set(lid, { session_id: s.session_id, ls: new LessonSession(answerKeyFor(essay, topic)) });
    s.phase = 'structure_lesson';
    s.persona = 'structure';
    s.ui = { mode: 'structure_lesson', lesson_id: lid, view: lessons.get(lid)!.ls.view() };
  } else {
    const it = L.items[0];
    const g = evidenceFor(ev, [it])[0]?.g;
    const where = g ? ` 자네 글 ${g.문장}번째 문장 "${g.인용}"을 보게. ${g.이유}` : '';
    out.push(msg('hunjang', `이번에는 '${it}'을 함께 보세. 이 항목은 ${ITEM_HINT[it] ?? '글을 더 낫게 하는 것'}을 보는 것일세.${where}`));
    out.push(msg('hunjang', '이 부분을 어떻게 보완하면 좋을지 자네 생각을 한두 문장으로 말해 보게.'));
    s.persona = 'hunjang';
    s.phase = 'lesson';
    s.ui = { mode: 'chat' };
  }
  return out;
}

function expressionStep(s: LocalSession, ev: EvalJson): ChatMessage[] {
  const L = s.lesson_plan!.lessons[s.step!.lesson];
  const list = evidenceFor(ev, L.items);
  const k = s.step!.idx;
  if (k >= list.length) return [];
  const { g } = list[k];
  s.phase = 'lesson';
  s.ui = { mode: 'chat' };
  return [msg('expression', `${g.문장}번째 문장의 "${g.인용}" 부분을 보시오. ${g.이유} 이 부분을 어떻게 고쳐 쓰면 좋겠소?`)];
}

function endLesson(s: LocalSession, ev: EvalJson, essay: string, topic: string, closing: ChatMessage[]): ChatMessage[] {
  const L = s.lesson_plan!.lessons[s.step!.lesson];
  L.status = 'done';
  const back: ChatMessage[] = [...closing];
  if (L.teacher !== 'hunjang') back.push(msg('hunjang', `${L.teacher_name}께 잘 배웠는가? 배운 것을 잊지 말게.`));
  s.persona = 'hunjang';
  s.step = null;
  return [...back, ...startLesson(s, ev, essay, topic)];
}

function finishAll(s: LocalSession): ChatMessage[] {
  s.phase = 'revision_offered';
  s.persona = 'hunjang';
  const sub = getSub(s.submission_id);
  s.ui = { mode: 'revision_offer', essay_text: sub.text };
  return [msg('hunjang', '오늘 수업은 여기까지일세. 배운 것을 살려 글을 고쳐 보겠는가? 고친 글을 내면 다시 평가해 주겠네. 물론 오늘은 여기서 마쳐도 좋네.')];
}

function chooseOrPlan(s: LocalSession, ev: EvalJson): ChatMessage[] {
  const low = ev.항목.filter(i => i.score <= 1).map(i => i.이름);
  if (low.length) {
    s.lesson_plan = { mode: 'required', lessons: planFor(low) };
    const named = ev.항목.filter(i => i.score <= 1).map(i => `${i.이름}(${scoreLabel(i.score)})`).join(', ');
    const course = s.lesson_plan.lessons.map(l => `${l.teacher_name}께 ${l.items.join('·')}`).join(', ');
    s.phase = 'ready';
    s.ui = { mode: 'confirm_start', confirm_label: '네, 배우겠습니다' };
    return [
      msg('hunjang', `${named}이(가) 아직 부족하구나.`),
      msg('hunjang', `그래서 오늘은 ${course}을(를) 차례로 배울 걸세. 준비되었는가?`),
    ];
  }
  const mid = ev.항목.filter(i => i.score <= 2);
  if (mid.length) {
    s.lesson_plan = { mode: 'choice', lessons: [] };
    s.phase = 'choosing';
    s.ui = { mode: 'choose_items', candidates: mid.map(i => ({ item: i.이름, area: i.영역, score: i.score, label: scoreLabel(i.score) })) };
    return [msg('hunjang', '크게 모자란 곳은 없구먼. 그래도 더 다듬고 싶은 것이 있다면 골라 보게. 고른 것만 가르쳐 주겠네.')];
  }
  s.lesson_plan = { mode: 'perfect', lessons: [] };
  return [msg('hunjang', '허허, 흠잡을 데가 없는 글이로구나! 오늘은 따로 가르칠 것이 없네.'), ...finishAll(s)];
}

// ---------------- 구현 ----------------
export const localBackend: Backend = {
  async health() { return true; },

  async submit(req) {
    await wait(1200);
    const parent = req.parent_id ? getSub(req.parent_id) : null;
    const ev = req.eval_json ?? mockEvaluate(req.topic, req.text, { improveFrom: parent?.eval_json });
    const id = `sub_${String(Date.now()).slice(-6)}${Math.floor(Math.random() * 10)}`;
    const d: SubmissionDetail = {
      submission_id: id, parent_id: req.parent_id, kind: req.parent_id ? 'revision' : 'original', source: req.source, input_method: req.input_method,
      topic: req.topic, topic_text: req.topic.text, text: req.text, text_preview: req.text.slice(0, 40), created_at: now(),
      area_avg: areaAvg(ev), can_take_to_seodang: req.source === 'seodang', eval_json: ev, scores: toScores(ev),
    };
    save(SUB_KEY, [d, ...subs()]);
    return { submission_id: id, created_at: d.created_at, eval_json: ev, scores: toScores(ev), evaluator: 'mock' };
  },

  async listSubmissions() {
    return subs().map(({ eval_json: _e, text: _t, scores: _s, topic: _p, ...rest }) => rest as SubmissionSummary);
  },
  async getSubmission(id) { return getSub(id); },

  async startSession(submissionId) {
    await wait(900);
    const sub = getSub(submissionId);
    if (sub.source === 'gwageo') throw new Error('과거시험 답안은 서당에 가져갈 수 없습니다.');
    const s: LocalSession = {
      session_id: `s_${Math.random().toString(36).slice(2, 10)}`, submission_id: submissionId, phase: 'lesson', persona: 'hunjang',
      messages: [], ui: { mode: 'chat' }, lesson_plan: null, scores: toScores(sub.eval_json), step: null, created_at: now(),
    };
    const name = getConfig().studentName;
    const fresh = [
      msg('hunjang', `어서 오게, ${name}. 자네 글을 찬찬히 읽어 보았네. ${sub.eval_json.한줄평.전반}`),
      ...chooseOrPlan(s, sub.eval_json),
    ];
    s.messages.push(...fresh);
    putSession(s);
    return turn(s, fresh);
  },

  async getSession(id) {
    const s = sessions()[id];
    if (!s) throw new Error('세션이 없습니다.');
    return { ...turn(s, s.messages), submission_id: s.submission_id };
  },

  async sendMessage(id, text, selected) {
    await wait(800);
    const s = sessions()[id];
    if (!s) throw new Error('세션이 없습니다.');
    if (s.phase === 'structure_lesson' || s.phase === 'ended') throw new Error('지금은 말할 수 없습니다.');
    const sub = getSub(s.submission_id);
    const ev = sub.eval_json;
    if (text) s.messages.push(msg('student', text));
    let fresh: ChatMessage[] = [];
    if (s.phase === 'ready') {
      fresh = [msg('hunjang', '좋네, 그럼 시작하세.'), ...startLesson(s, ev, sub.text, sub.topic_text)];
    } else if (s.phase === 'choosing') {
      const picked = selected ?? [];
      if (!picked.length) fresh = [msg('hunjang', '그래, 오늘은 고를 것이 없다니 수업 없이 마치세.'), ...finishAll(s)];
      else {
        s.lesson_plan = { mode: 'choice', lessons: planFor(picked) };
        fresh = [msg('hunjang', `좋네. ${picked.join(', ')}을(를) 배워 보세.`), ...startLesson(s, ev, sub.text, sub.topic_text)];
      }
    } else if (s.phase === 'revision_offered') {
      fresh = [msg('hunjang', '글을 고치려면 "글 고치기"를, 오늘은 그만하려면 "서당 나가기"를 누르게.')];
    } else if (s.step) {
      const L = s.lesson_plan!.lessons[s.step.lesson];
      if (L.teacher === 'expression') {
        s.step.idx++;
        const more = expressionStep(s, ev);
        const praise = msg('expression', /\S/.test(text) ? '좋소. 바로 그렇게 고치면 되오. 고친 표현을 글에도 옮겨 두시오.' : '괜찮소, 다음 것을 봅시다.');
        fresh = more.length ? [praise, ...more] : endLesson(s, ev, sub.text, sub.topic_text, [praise, msg('expression', '표현 수업은 여기까지요. 이제 훈장님께 돌아가시오.')]);
      } else {
        fresh = endLesson(s, ev, sub.text, sub.topic_text, [msg('hunjang', '옳거니, 좋은 생각이네. 그 생각을 글에 담으면 한결 나아질 걸세.')]);
      }
    } else {
      fresh = [msg('hunjang', '허허, 그래. 궁금한 것이 있으면 무엇이든 물어보게.')];
    }
    s.messages.push(...fresh);
    putSession(s);
    return turn(s, fresh);
  },

  async revision(id, text) {
    const s = sessions()[id];
    if (!s || s.phase !== 'revision_offered') throw new Error('지금은 고친 글을 낼 수 없습니다.');
    const old = getSub(s.submission_id);
    const r = await localBackend.submit({ student_id: getConfig().studentId, source: 'seodang', input_method: 'typed', topic: old.topic ?? { id: '', text: old.topic_text }, text, eval_json: null, parent_id: old.submission_id });
    s.phase = 'ended';
    s.ui = { mode: 'reevaluated', before: toScores(old.eval_json), after: r.scores, new_submission_id: r.submission_id };
    const up = r.scores.filter((x, i) => x.score > (s.ui.before![i]?.score ?? 0)).length;
    const fresh = [msg('hunjang', up ? `고친 글을 다시 보았네. ${up}개 항목이 나아졌구나! 오늘 수고 많았네.` : '고친 글을 다시 보았네. 오늘 배운 것을 다음 글에서도 꼭 살려 보게.')];
    s.messages.push(...fresh);
    putSession(s);
    return turn(s, fresh);
  },

  async leave(id) {
    const s = sessions()[id];
    if (!s) throw new Error('세션이 없습니다.');
    s.phase = 'ended';
    s.ui = { mode: 'ended' };
    const fresh = [msg('hunjang', '그래, 오늘은 여기까지 하세. 또 글을 써서 찾아오게.')];
    s.messages.push(...fresh);
    putSession(s);
    return turn(s, fresh);
  },

  async getLesson(id) {
    const L = lessons.get(id);
    if (!L) throw new Error('도식 수업이 없습니다.');
    return { lesson_id: id, session_id: L.session_id, teacher_name: '정약용 선생', ended: !!L.ls.result, view: L.ls.view(), result: L.ls.result };
  },

  async lessonAction(id, op) {
    const L = lessons.get(id);
    if (!L) throw new Error('도식 수업이 없습니다.');
    const ls = L.ls;
    let result: ActionResponse['result'] = null;
    try {
      switch (op.op) {
        case 'place_slot': result = { pid: ls.placeSlot(op.args.role) }; break;
        case 'remove_piece': ls.removePiece(op.args.pid); break;
        case 'put_text': ls.putText(op.args.pid, op.args.text); break;
        case 'clear_text': ls.clearText(op.args.pid); break;
        case 'connect': ls.connect(op.args.a, op.args.b); break;
        case 'disconnect': ls.disconnect(op.args.a, op.args.b); break;
        case 'submit': result = ls.submit(); break;
        case 'give_up': result = ls.giveUp(); break;
      }
    } catch (e) {
      if (e instanceof LessonError) return { ok: false, result: null, view: ls.view(), ended: false, error: e.message, turn: null };
      throw e;
    }
    let t: TurnResponse | null = null;
    if (ls.result) {
      const s = sessions()[L.session_id];
      const sub = getSub(s.submission_id);
      const closing = [msg('structure', ls.result.message)];
      const fresh = endLesson(s, sub.eval_json, sub.text, sub.topic_text, closing);
      s.messages.push(...fresh);
      putSession(s);
      t = turn(s, fresh);
    }
    return { ok: true, result, view: ls.view(), ended: !!ls.result, error: null, turn: t };
  },
};
