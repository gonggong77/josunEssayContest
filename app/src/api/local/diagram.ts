// 구성 스승(정약용 선생) 도식 수업 — hyeonkyeong/hunjang/hunjang/structure_teacher.py(6유형 칸 모델)를 TypeScript로 옮긴 것.
// 서버 없이(로컬 목업) 시연할 때만 쓴다. 서버가 켜져 있으면 /lessons/{id}/actions 가 같은 일을 한다.
// 칸 규칙은 hunjang/diagram_templates.py TEMPLATES 와 같다(라벨·앵커·이을 수 있는 칸).
import type { DiagramView, LessonResult, Piece, Slot } from '../types';

interface RoleRule { label: string; out: string[] }
interface Template { label: string; anchors: string[]; roles: Record<string, RoleRule> }
const R = (label: string, out: string[] = []): RoleRule => ({ label, out });

export const TEMPLATES: Record<string, Template> = {
  summary: { label: '요약·설명형', anchors: ['target', 'main'], roles: {
    target: R('설명 대상'), main: R('중심 내용'), feature: R('핵심 개념·특성', ['main']), detail: R('설명·예시', ['feature']), synthesis: R('종합 정리'),
  } },
  compare: { label: '비교·대조형', anchors: ['subject_a', 'subject_b'], roles: {
    subject_a: R('대상 A'), subject_b: R('대상 B'), criterion: R('비교 기준'), a_side: R('A의 특성', ['criterion']), b_side: R('B의 특성', ['criterion']),
    verdict: R('공통점·차이점', ['criterion']), synthesis: R('종합'), evaluation: R('평가'),
  } },
  cause_effect: { label: '원인·영향 분석형', anchors: ['phenomenon'], roles: {
    phenomenon: R('현상·문제'), cause: R('원인', ['phenomenon', 'cause']), effect: R('영향', ['phenomenon']), conclusion: R('결론·시사점'), response_dir: R('대응 방향'),
  } },
  rebuttal: { label: '비판·반박형', anchors: ['claim_target'], roles: {
    claim_target: R('대상 주장'), opp_reason: R('상대 논거', ['claim_target']), rebuttal: R('반박', ['opp_reason', 'claim_target']), rebut_basis: R('반박 근거', ['rebuttal']),
    re_counter: R('예상 재반론'), re_rebuttal: R('재반박', ['re_counter']), stance: R('필자 입장·대안'), stance_basis: R('입장 근거', ['stance']), stance_plan: R('방안', ['stance']),
  } },
  problem_solving: { label: '문제 해결형', anchors: ['problem'], roles: {
    problem: R('문제 상황'), severity: R('심각성', ['problem']), cause: R('원인(진단)'), solution: R('해결 방안', ['cause']),
    solution_basis: R('실현 가능성·타당성 근거', ['solution']), limit: R('예상 한계·부작용'), remedy: R('보완', ['limit']), conclusion: R('결론'),
  } },
  argument: { label: '주장·논증형', anchors: ['stance'], roles: {
    background: R('배경·문제 제기'), stance: R('필자 입장'), reason: R('근거', ['stance']), support: R('뒷받침(사례·자료·설명)', ['reason']),
    objection: R('예상 반론·한계'), response: R('대응', ['objection']), conclusion: R('결론'), proposal: R('제안·바람'),
  } },
};

export const roleLabel = (type: string, role: string) => TEMPLATES[type]?.roles[role]?.label ?? role;
export function rolesOf(type: string): Slot[] {
  const t = TEMPLATES[type];
  return Object.entries(t.roles).map(([role, s]) => ({ role, label: s.label, anchor: t.anchors.includes(role), links_to: [...s.out] }));
}

// 정답지(diagram_templates.validate_answer_key 결과와 같은 모양)
export interface KeyNode { id: string; role: string; role_label?: string; text: string; missing: boolean; tag?: string }
export interface AnswerKey { version?: string; topic: string; type: string; type_label: string; relation?: string; nodes: KeyNode[]; edges: { from: string; to: string }[] }

export const INSTRUCTIONS: Record<number, string> = {
  0: "이 글은 '{type_label}'의 짜임이오. 처음 주어진 칸을 실마리로, 남은 칸을 놓고 글귀를 채운 뒤 칸끼리 이어 글의 짜임을 완성해 보시오.",
  1: '칸의 절반을 보여 주었소. 남은 칸과 글귀를 채워 보시오.',
  2: '칸과 이음을 모두 보여 주었소. 빈 칸에 알맞은 글귀를 넣어 보시오.',
  3: '글귀의 절반을 보여 주었소. 남은 글귀를 넣어 보시오.',
};
const MISSING_NOTE = '흐리게 보이는 칸은 자네 글에 없는 자리요. 이번 퍼즐에서는 채우지 않아도 되오.';
export const ENDINGS = {
  normal: '수업은 여기까지요. 글의 짜임을 눈으로 보았으니, 다음 글을 쓸 때 이 도식을 떠올려 보시오.',
  perfect: '참으로 훌륭하오! 도움 없이 단번에 글의 짜임을 짚어 냈구려. 글의 뼈대를 보는 눈이 이미 트였소.',
};
const MISSING_ENDING = ' 그리고 자네 글에 비어 있던 자리({labels})도 다음 글에서는 채워 보시오.';

export class LessonError extends Error {}

function shuffled<T>(arr: T[], seed: number): T[] {
  const a = arr.slice();
  let s = seed || 1;
  for (let i = a.length - 1; i > 0; i--) {
    s = (s * 1103515245 + 12345) & 0x7fffffff;
    const j = s % (i + 1);
    [a[i], a[j]] = [a[j], a[i]];
  }
  return a;
}

const ek = (a: string, b: string) => `${a}\u0000${b}`;
const dk = (k: string) => k.split('\u0000') as [string, string];
interface P { pid: string; role: string; text: string | null; role_locked: boolean; text_locked: boolean }

export class LessonSession {
  static FREE_BUILD = [0, 1];
  key: AnswerKey;
  type: string;
  tpl: Template;
  byId: Record<string, KeyNode> = {};
  nodeByText: Record<string, KeyNode> = {};
  missingNodes: KeyNode[];
  want = new Set<string>();
  nbrs: Record<string, [string, string]> = {};
  anchors: string[];
  mid: string[];
  slotOrder: string[];
  textOrder: string[];
  optionOrder: string[];
  hintsUsed = 0;
  attempts = 0;
  result: LessonResult | null = null;
  seq = 0;
  pieces = new Map<string, P>();
  edges = new Map<string, boolean>();   // true = 주어진 이음(지울 수 없음)

  constructor(key: AnswerKey, seed = 7) {
    if (!TEMPLATES[key.type]) throw new LessonError(`없는 유형: ${key.type}`);
    this.key = key;
    this.type = key.type;
    this.tpl = TEMPLATES[key.type];
    for (const n of key.nodes) this.byId[n.id] = n;
    this.missingNodes = key.nodes.filter(n => n.missing);
    const live = key.nodes.filter(n => !n.missing);
    for (const n of live) this.nodeByText[n.text] = n;
    for (const e of key.edges) if (!this.byId[e.from].missing && !this.byId[e.to].missing) this.want.add(ek(e.from, e.to));
    for (const n of live) {
      const inc = [...this.want].map(dk).filter(([, b]) => b === n.id).map(([a]) => a).sort().join(',');
      const out = [...this.want].map(dk).filter(([a]) => a === n.id).map(([, b]) => b).sort().join(',');
      this.nbrs[n.id] = [inc, out];
    }
    this.anchors = live.filter(n => this.tpl.anchors.includes(n.role)).map(n => n.id);
    this.mid = live.filter(n => !this.tpl.anchors.includes(n.role)).map(n => n.id);
    if (!this.mid.length) throw new LessonError('학생이 채울 칸이 없다');
    this.slotOrder = shuffled(this.mid, seed);
    this.textOrder = shuffled(this.mid, seed + 1);
    this.optionOrder = shuffled(this.mid, seed + 2);
    this.buildState(0);
  }

  private buildState(stage: number, carry?: [Map<string, P>, Map<string, boolean>]) {
    this.pieces = new Map();
    this.edges = new Map();
    for (const nid of this.anchors) { const n = this.byId[nid]; this.pieces.set(nid, { pid: nid, role: n.role, text: n.text, role_locked: true, text_locked: true }); }
    const k = Math.floor(this.mid.length / 2);
    if (stage >= 1) {
      const shown = stage === 1 ? this.slotOrder.slice(0, k) : this.mid;
      for (const nid of shown) this.pieces.set(nid, { pid: nid, role: this.byId[nid].role, text: null, role_locked: true, text_locked: false });
    }
    for (const w of this.want) { const [a, b] = dk(w); if (this.pieces.has(a) && this.pieces.has(b)) this.edges.set(w, true); }
    if (stage >= 3) {
      const reveal = stage === 3 ? this.textOrder.slice(0, k) : this.mid;
      for (const nid of reveal) { const p = this.pieces.get(nid)!; p.text = this.byId[nid].text; p.text_locked = true; }
    }
    if (carry) this.carryOver(carry[0], carry[1]);
  }

  private equivalent(u: string, v: string) {
    return u === v || (this.byId[u].role === this.byId[v].role && this.nbrs[u][0] === this.nbrs[v][0] && this.nbrs[u][1] === this.nbrs[v][1]);
  }

  // 힌트로 상태를 새로 만든 뒤, 학생이 맞게 놓은 칸·글귀·이음을 옮겨 온다
  private carryOver(oldPieces: Map<string, P>, oldEdges: Map<string, boolean>) {
    const mapping: Record<string, string> = {};
    const filled = new Set<string>();
    for (const p of oldPieces.values()) if (this.anchors.includes(p.pid)) mapping[p.pid] = p.pid;
    for (const p of oldPieces.values()) {
      if (mapping[p.pid] || p.text === null) continue;
      const v = this.nodeByText[p.text];
      if (!v || v.role !== p.role) continue;
      const shown = this.pieces.get(v.id);
      if (shown && shown.text === p.text) { mapping[p.pid] = v.id; continue; }
      let cands: string[];
      if (this.byId[p.pid]) {
        if (!this.equivalent(p.pid, v.id)) continue;
        cands = [p.pid, v.id];
      } else cands = [v.id];
      let placed = false;
      for (const t of cands) {
        const q = this.pieces.get(t);
        if (!q) continue;
        if (q.text === null && !filled.has(t)) { q.text = p.text; filled.add(t); mapping[p.pid] = t; placed = true; break; }
        if (q.text === p.text) { mapping[p.pid] = t; placed = true; break; }
      }
      if (!placed && !this.byId[p.pid] && !this.pieces.has(v.id)) {
        this.pieces.set(p.pid, { pid: p.pid, role: p.role, text: p.text, role_locked: false, text_locked: false });
        mapping[p.pid] = p.pid;
      }
    }
    const nodeOf = (pid: string) => { const q = this.pieces.get(pid)!; return q.text ? this.nodeByText[q.text].id : pid; };
    for (const [k, locked] of oldEdges) {
      const [a, b] = dk(k);
      const na = mapping[a], nb = mapping[b];
      if (locked || !na || !nb || this.edges.has(ek(na, nb))) continue;
      if (this.want.has(ek(nodeOf(na), nodeOf(nb)))) this.edges.set(ek(na, nb), false);
    }
  }

  private requireOpen() { if (this.result) throw new LessonError('수업이 이미 끝났다'); }
  private piece(pid: string) { const p = this.pieces.get(pid); if (!p) throw new LessonError(`없는 조각: ${pid}`); return p; }
  private freeBuild() { return LessonSession.FREE_BUILD.includes(this.hintsUsed); }

  placeSlot(role: string) {
    this.requireOpen();
    if (!this.freeBuild()) throw new LessonError('칸이 모두 주어졌다');
    if (!this.tpl.roles[role]) throw new LessonError(`이 유형에 없는 칸: '${role}'`);
    const pid = `stu${++this.seq}`;
    this.pieces.set(pid, { pid, role, text: null, role_locked: false, text_locked: false });
    return pid;
  }
  removePiece(pid: string) {
    this.requireOpen();
    if (this.piece(pid).role_locked) throw new LessonError('주어진 칸은 지울 수 없다');
    this.pieces.delete(pid);
    for (const k of [...this.edges.keys()]) if (dk(k).includes(pid)) this.edges.delete(k);
  }
  putText(pid: string, text: string) {
    this.requireOpen();
    const p = this.piece(pid);
    if (p.text_locked) throw new LessonError('주어진 글귀는 바꿀 수 없다');
    if (!this.options().includes(text)) throw new LessonError(`보기에 없는 글귀: '${text}'`);
    p.text = text;
  }
  clearText(pid: string) {
    this.requireOpen();
    const p = this.piece(pid);
    if (p.text_locked) throw new LessonError('주어진 글귀는 지울 수 없다');
    p.text = null;
  }
  connect(a: string, b: string) {
    this.requireOpen();
    if (!this.freeBuild()) throw new LessonError('이음이 모두 주어졌다');
    const pa = this.piece(a), pb = this.piece(b);
    if (a === b || this.edges.has(ek(a, b))) throw new LessonError('이어질 수 없는 이음');
    if (!this.tpl.roles[pa.role].out.includes(pb.role)) {
      throw new LessonError(`'${roleLabel(this.type, pa.role)}' 칸은 '${roleLabel(this.type, pb.role)}' 칸에 이을 수 없다`);
    }
    this.edges.set(ek(a, b), false);
  }
  disconnect(a: string, b: string) {
    this.requireOpen();
    const k = ek(a, b);
    if (!this.edges.has(k)) throw new LessonError('없는 이음');
    if (this.edges.get(k)) throw new LessonError('주어진 이음은 지울 수 없다');
    this.edges.delete(k);
  }
  submit() {
    this.requireOpen();
    this.attempts++;
    if (!this.isCorrect()) return { ended: false, correct: false, stage: this.hintsUsed, instruction: null, result: null };
    return this.finish(this.hintsUsed === 0 && this.attempts === 1 ? 'perfect' : 'normal', true);
  }
  giveUp() {
    this.requireOpen();
    const old: [Map<string, P>, Map<string, boolean>] = [this.pieces, this.edges];
    this.hintsUsed++;
    this.buildState(this.hintsUsed, this.hintsUsed < 4 ? old : undefined);
    if (this.hintsUsed >= 4) return this.finish('normal', false);
    return { ended: false, correct: null, stage: this.hintsUsed, instruction: this.instruction(), result: null };
  }
  private finish(ending: 'perfect' | 'normal', solved: boolean) {
    const miss = this.missingLabels();
    const message = ENDINGS[ending] + (miss.length ? MISSING_ENDING.replace('{labels}', miss.join(', ')) : '');
    this.result = { ending, hints_used: this.hintsUsed, solved_by_student: solved, attempts: this.attempts, message, type: this.type, missing_roles: miss };
    return { ended: true, correct: solved, stage: this.hintsUsed, instruction: null, result: this.result };
  }
  private isCorrect() {
    const seen = new Set<string>();
    for (const p of this.pieces.values()) {
      if (p.text === null || seen.has(p.text)) return false;
      const n = this.nodeByText[p.text];
      if (!n || n.role !== p.role) return false;
      seen.add(p.text);
    }
    if (seen.size !== Object.keys(this.nodeByText).length) return false;
    const got = new Set([...this.edges.keys()].map(k => { const [a, b] = dk(k); return ek(this.nodeByText[this.pieces.get(a)!.text!].id, this.nodeByText[this.pieces.get(b)!.text!].id); }));
    return got.size === this.want.size && [...this.want].every(w => got.has(w));
  }
  missingLabels() {
    const out: string[] = [];
    for (const n of this.missingNodes) { const l = n.role_label ?? roleLabel(this.type, n.role); if (!out.includes(l)) out.push(l); }
    return out;
  }
  instruction() {
    if (this.result) return null;
    let s = INSTRUCTIONS[this.hintsUsed].replace('{type_label}', this.key.type_label);
    if (this.hintsUsed === 0 && this.missingNodes.length) s += ' ' + MISSING_NOTE;
    return s;
  }
  options() {
    const used = new Set([...this.pieces.values()].map(p => p.text).filter(Boolean));
    return this.optionOrder.map(i => this.byId[i].text).filter(t => !used.has(t));
  }
  view(): DiagramView {
    const tags: Record<string, string> = {};
    for (const n of Object.values(this.nodeByText)) if (n.tag) tags[n.text] = n.tag;
    return {
      stage: this.hintsUsed,
      type: this.type,
      type_label: this.key.type_label,
      relation: this.key.relation ?? null,
      instruction: this.instruction(),
      slots: rolesOf(this.type),
      pieces: [...this.pieces.values()].map((p): Piece => ({ ...p, role_label: roleLabel(this.type, p.role), tag: p.text ? tags[p.text] ?? null : null })),
      edges: [...this.edges.entries()].map(([k, locked]) => { const [from, to] = dk(k); return { from, to, locked }; }),
      options: this.options(),
      missing: this.missingNodes.map(n => ({ role: n.role, role_label: n.role_label ?? roleLabel(this.type, n.role) })),
      can_build: !this.result && this.freeBuild(),
    };
  }
}
