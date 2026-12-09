// 구성 스승(이이 선생) 도식 수업 — hyeonkyeong/구성스승_도식수업.ipynb 의 LessonSession을 TypeScript로 옮긴 것.
// 서버 없이(로컬 목업) 시연할 때만 쓴다. 서버가 켜져 있으면 /lessons/{id}/actions 가 같은 일을 한다.
import type { DiagramView, Piece, Shape } from '../types';

export type NodeType = 'start' | 'end' | 'claim' | 'evidence' | 'premise' | 'counter';
export interface KeyNode { id: string; type: NodeType; text: string }
export interface AnswerKey { topic: string; nodes: KeyNode[]; edges: { from: string; to: string }[] }

export const SHAPE_LABEL: Record<Shape, string> = {
  terminal: '단말',
  rect: '사각형(주장)',
  parallelogram: '평행사변형(근거)',
  hexagon: '육각형(전제)',
  diamond: '마름모(반론)',
};
export const SHAPES = Object.keys(SHAPE_LABEL) as Shape[];
const NODE_SHAPE: Record<NodeType, Shape> = {
  start: 'terminal', end: 'terminal', claim: 'rect', evidence: 'parallelogram', premise: 'hexagon', counter: 'diamond',
};
const TERMINALS: NodeType[] = ['start', 'end'];

export const INSTRUCTIONS: Record<number, string> = {
  0: '글의 처음과 끝만 보이오. 그 사이를 도형과 글귀로 채워, 이 글의 짜임을 완성해 보시오.',
  1: '도식의 절반을 보여 주었소. 남은 도형과 글귀를 채워 보시오.',
  2: '도식의 모양을 모두 보여 주었소. 빈 도형에 알맞은 글귀를 넣어 보시오.',
  3: '글귀의 절반을 보여 주었소. 남은 글귀를 넣어 보시오.',
};
export const ENDINGS = {
  normal: '수업은 여기까지요. 글의 짜임을 눈으로 보았으니, 다음 글을 쓸 때 이 도식을 떠올려 보시오.',
  perfect: '참으로 훌륭하오! 도움 없이 단번에 글의 짜임을 짚어 냈구려. 글의 뼈대를 보는 눈이 이미 트였소.',
};

export class LessonError extends Error {}

export interface LessonResult { ending: 'perfect' | 'normal'; hints_used: number; solved_by_student: boolean; attempts: number; message: string }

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

export class LessonSession {
  static FREE_BUILD = [0, 1];
  key: AnswerKey;
  byId: Record<string, KeyNode> = {};
  nodeByText: Record<string, KeyNode> = {};
  nbrs: Record<string, [string, string]> = {};
  mid: string[];
  shapeOrder: string[];
  textOrder: string[];
  optionOrder: string[];
  hintsUsed = 0;
  attempts = 0;
  result: LessonResult | null = null;
  seq = 0;
  pieces = new Map<string, Piece>();
  edges = new Map<string, boolean>();

  constructor(key: AnswerKey, seed = 7) {
    this.key = key;
    for (const n of key.nodes) { this.byId[n.id] = n; this.nodeByText[n.text] = n; }
    for (const id of Object.keys(this.byId)) {
      const inc = key.edges.filter(e => e.to === id).map(e => e.from).sort().join(',');
      const out = key.edges.filter(e => e.from === id).map(e => e.to).sort().join(',');
      this.nbrs[id] = [inc, out];
    }
    this.mid = key.nodes.filter(n => !TERMINALS.includes(n.type)).map(n => n.id);
    this.shapeOrder = shuffled(this.mid, seed);
    this.textOrder = shuffled(this.mid, seed + 1);
    this.optionOrder = shuffled(this.mid, seed + 2);
    this.buildState(0);
  }

  private buildState(stage: number, carry?: [Map<string, Piece>, Map<string, boolean>]) {
    this.pieces = new Map();
    this.edges = new Map();
    for (const n of this.key.nodes) {
      if (TERMINALS.includes(n.type)) this.pieces.set(n.id, { pid: n.id, shape: 'terminal', text: n.text, shape_locked: true, text_locked: true });
    }
    const k = Math.floor(this.mid.length / 2);
    if (stage >= 1) {
      const shown = new Set(stage === 1 ? this.shapeOrder.slice(0, k) : this.mid);
      for (const nid of shown) this.pieces.set(nid, { pid: nid, shape: NODE_SHAPE[this.byId[nid].type], text: null, shape_locked: true, text_locked: false });
      const visible = new Set([...shown, ...this.key.nodes.filter(n => TERMINALS.includes(n.type)).map(n => n.id)]);
      for (const e of this.key.edges) if (visible.has(e.from) && visible.has(e.to)) this.edges.set(ek(e.from, e.to), true);
    }
    if (stage >= 3) {
      const reveal = stage === 3 ? this.textOrder.slice(0, k) : this.mid;
      for (const nid of reveal) { const p = this.pieces.get(nid)!; p.text = this.byId[nid].text; p.text_locked = true; }
    }
    if (carry) this.carryOver(carry[0], carry[1]);
  }

  private equivalent(u: string, v: string) {
    return u === v || (this.byId[u].type === this.byId[v].type && this.nbrs[u][0] === this.nbrs[v][0] && this.nbrs[u][1] === this.nbrs[v][1]);
  }

  private carryOver(oldPieces: Map<string, Piece>, oldEdges: Map<string, boolean>) {
    const mapping: Record<string, string> = {};
    const filled = new Set<string>();
    for (const p of oldPieces.values()) if (this.byId[p.pid] && TERMINALS.includes(this.byId[p.pid].type)) mapping[p.pid] = p.pid;
    for (const p of oldPieces.values()) {
      if (mapping[p.pid] || p.text === null) continue;
      const v = this.nodeByText[p.text];
      if (!v || NODE_SHAPE[v.type] !== p.shape) continue;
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
        this.pieces.set(p.pid, { pid: p.pid, shape: p.shape, text: p.text, shape_locked: false, text_locked: false });
        mapping[p.pid] = p.pid;
      }
    }
    const nodeOf = (pid: string) => { const q = this.pieces.get(pid)!; return q.text ? this.nodeByText[q.text].id : pid; };
    const want = new Set(this.key.edges.map(e => ek(e.from, e.to)));
    for (const [k, locked] of oldEdges) {
      const [a, b] = dk(k);
      const na = mapping[a], nb = mapping[b];
      if (locked || !na || !nb || this.edges.has(ek(na, nb))) continue;
      if (want.has(ek(nodeOf(na), nodeOf(nb)))) this.edges.set(ek(na, nb), false);
    }
  }

  private requireOpen() { if (this.result) throw new LessonError('수업이 이미 끝났소.'); }
  private piece(pid: string) { const p = this.pieces.get(pid); if (!p) throw new LessonError('없는 조각이오.'); return p; }

  placeShape(shape: Shape) {
    this.requireOpen();
    if (!LessonSession.FREE_BUILD.includes(this.hintsUsed)) throw new LessonError('도형은 이미 모두 주어졌소.');
    const pid = `stu${++this.seq}`;
    this.pieces.set(pid, { pid, shape, text: null, shape_locked: false, text_locked: false });
    return pid;
  }
  removePiece(pid: string) {
    this.requireOpen();
    if (this.piece(pid).shape_locked) throw new LessonError('주어진 도형은 지울 수 없소.');
    this.pieces.delete(pid);
    for (const k of [...this.edges.keys()]) if (dk(k).includes(pid)) this.edges.delete(k);
  }
  putText(pid: string, text: string) {
    this.requireOpen();
    const p = this.piece(pid);
    if (p.text_locked) throw new LessonError('주어진 글귀는 바꿀 수 없소.');
    if (!this.options().includes(text)) throw new LessonError('보기에 없는 글귀요.');
    p.text = text;
  }
  clearText(pid: string) {
    this.requireOpen();
    const p = this.piece(pid);
    if (p.text_locked) throw new LessonError('주어진 글귀는 지울 수 없소.');
    p.text = null;
  }
  connect(a: string, b: string) {
    this.requireOpen();
    if (!LessonSession.FREE_BUILD.includes(this.hintsUsed)) throw new LessonError('화살표는 이미 모두 주어졌소.');
    this.piece(a); this.piece(b);
    if (a === b || this.edges.has(ek(a, b))) throw new LessonError('이을 수 없는 화살표요.');
    this.edges.set(ek(a, b), false);
  }
  disconnect(a: string, b: string) {
    this.requireOpen();
    const k = ek(a, b);
    if (!this.edges.has(k)) throw new LessonError('없는 화살표요.');
    if (this.edges.get(k)) throw new LessonError('주어진 화살표는 지울 수 없소.');
    this.edges.delete(k);
  }
  submit() {
    this.requireOpen();
    this.attempts++;
    if (!this.isCorrect()) return { ended: false, correct: false };
    return this.finish(this.hintsUsed === 0 && this.attempts === 1 ? 'perfect' : 'normal', true);
  }
  giveUp() {
    this.requireOpen();
    const old: [Map<string, Piece>, Map<string, boolean>] = [this.pieces, this.edges];
    this.hintsUsed++;
    this.buildState(this.hintsUsed, this.hintsUsed < 4 ? old : undefined);
    if (this.hintsUsed >= 4) return this.finish('normal', false);
    return { ended: false, correct: null };
  }
  private finish(ending: 'perfect' | 'normal', solved: boolean) {
    this.result = { ending, hints_used: this.hintsUsed, solved_by_student: solved, attempts: this.attempts, message: ENDINGS[ending] };
    return { ended: true, correct: solved };
  }
  private isCorrect() {
    const shapeOf: Record<string, Shape> = {};
    for (const p of this.pieces.values()) {
      if (p.text === null || shapeOf[p.text]) return false;
      shapeOf[p.text] = p.shape;
    }
    const expected = Object.fromEntries(this.key.nodes.map(n => [n.text, NODE_SHAPE[n.type]]));
    if (Object.keys(shapeOf).length !== Object.keys(expected).length) return false;
    for (const t in expected) if (shapeOf[t] !== expected[t]) return false;
    const got = new Set([...this.edges.keys()].map(k => { const [a, b] = dk(k); return ek(this.pieces.get(a)!.text!, this.pieces.get(b)!.text!); }));
    const want = new Set(this.key.edges.map(e => ek(this.byId[e.from].text, this.byId[e.to].text)));
    return got.size === want.size && [...want].every(w => got.has(w));
  }
  options() {
    const used = new Set([...this.pieces.values()].map(p => p.text).filter(Boolean));
    return this.optionOrder.map(i => this.byId[i].text).filter(t => !used.has(t));
  }
  view(): DiagramView {
    return {
      stage: this.hintsUsed,
      instruction: this.result ? null : INSTRUCTIONS[this.hintsUsed] ?? null,
      pieces: [...this.pieces.values()].map(p => ({ ...p })),
      edges: [...this.edges.entries()].map(([k, locked]) => { const [from, to] = dk(k); return { from, to, locked }; }),
      options: this.options(),
      can_build: !this.result && LessonSession.FREE_BUILD.includes(this.hintsUsed),
    };
  }
}
