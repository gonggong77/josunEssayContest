// 도식 수업 화면(DiagramBoard)의 순수 계산: 칸을 이음에 따라 나무 모양으로 늘어놓기, 이을 수 있는 칸, 안내 문구.
// 화면과 따로 두어 테스트한다(src/__tests__/diagram_model.test.mjs).
import type { ActionResponse, DiagramOp, DiagramView, Piece } from '../api/types';

// 칸 종류마다 색(템플릿 순서대로 돌려 쓴다). 앵커(처음 주어진 칸)는 진한 색.
const PALETTE = [
  { bg: '#dfe5f1', fg: '#22355c', line: '#7d8fb8' },
  { bg: '#e1ecdc', fg: '#2f4a2b', line: '#86a77c' },
  { bg: '#fbe8c9', fg: '#6b4510', line: '#d0a35a' },
  { bg: '#f6dcd4', fg: '#7d2a1c', line: '#cf8a76' },
  { bg: '#eadff1', fg: '#4b2a5c', line: '#a487b6' },
  { bg: '#e0eeee', fg: '#1f4b4b', line: '#77a9a9' },
  { bg: '#f1ead9', fg: '#5a4a24', line: '#b9a46c' },
  { bg: '#efe0e6', fg: '#5c2a3e', line: '#b98399' },
  { bg: '#e6e9d8', fg: '#45501f', line: '#9fa86a' },
];
const ANCHOR = { bg: '#3b3330', fg: '#fff', line: '#3b3330' };

export function roleStyle(view: DiagramView, role: string) {
  const i = view.slots.findIndex(s => s.role === role);
  if (i >= 0 && view.slots[i].anchor) return ANCHOR;
  return PALETTE[(i < 0 ? 0 : i) % PALETTE.length];
}

export interface TreeNode { piece: Piece; children: TreeNode[] }

// 화살표 a→b 는 'a가 b에 딸린다'는 뜻이라, a를 b 아래에 늘어놓는다.
// 나가는 화살표가 없는 칸은 맨 위(뿌리). 순환하거나 화살표가 여러 개면 첫 화살표만 따라가고 나머지는 칸 카드에 적는다.
export function buildTree(view: DiagramView): TreeNode[] {
  const order = (p: Piece) => {
    const i = view.slots.findIndex(s => s.role === p.role);
    return (view.slots[i]?.anchor ? -100 : 0) + (i < 0 ? 99 : i);
  };
  const pieces = [...view.pieces].sort((a, b) => order(a) - order(b));
  const byId = new Map(pieces.map(p => [p.pid, p]));
  const parent = new Map<string, string>();
  for (const e of view.edges) if (!parent.has(e.from) && byId.has(e.to) && e.from !== e.to) parent.set(e.from, e.to);
  // 순환 끊기: 위로 따라가다 자기를 만나면 그 칸을 뿌리로 둔다
  for (const p of pieces) {
    const seen = new Set<string>([p.pid]);
    let cur = parent.get(p.pid);
    while (cur) {
      if (seen.has(cur)) { parent.delete(p.pid); break; }
      seen.add(cur);
      cur = parent.get(cur);
    }
  }
  const nodes = new Map(pieces.map(p => [p.pid, { piece: p, children: [] as TreeNode[] }]));
  const roots: TreeNode[] = [];
  for (const p of pieces) {
    const up = parent.get(p.pid);
    (up ? nodes.get(up)!.children : roots).push(nodes.get(p.pid)!);
  }
  return roots;
}

// 이 칸에서 화살표를 이을 수 있는 칸(템플릿 규칙 기준, 이미 이은 것·자기 자신 제외)
export function linkTargets(view: DiagramView, pid: string): Piece[] {
  const p = view.pieces.find(x => x.pid === pid);
  if (!p) return [];
  const allowed = view.slots.find(s => s.role === p.role)?.links_to ?? [];
  return view.pieces.filter(q => q.pid !== pid && allowed.includes(q.role) && !view.edges.some(e => e.from === pid && e.to === q.pid));
}

export const canLinkFrom = (view: DiagramView, p: Piece) => (view.slots.find(s => s.role === p.role)?.links_to.length ?? 0) > 0;

// 틀린 제출 뒤 안내. 서버는 정답 여부만 주므로(오답 내용은 알려 주지 않는 수업 방식), 화면에서 볼 수 있는 빈 곳만 짚는다.
export function wrongSubmitNote(view: DiagramView): string {
  const empty = view.pieces.filter(p => !p.text).length;
  const left = view.options.length;
  const unlinked = view.pieces.filter(p => canLinkFrom(view, p) && !view.edges.some(e => e.from === p.pid)).length;
  const parts: string[] = [];
  if (empty) parts.push(`글귀가 빈 칸 ${empty}개`);
  if (left) parts.push(`아직 놓지 않은 보기 ${left}개`);
  if (unlinked && view.can_build !== false) parts.push(`화살표를 잇지 않은 칸 ${unlinked}개`);
  const where = parts.length ? `${parts.join(', ')}가 남았소. ` : '칸의 종류와 글귀, 화살표 방향을 다시 살펴보시오. ';
  return `아직 맞지 않소. ${where}모르겠으면 '잘 모르겠어요'를 눌러 힌트를 받으시오.`;
}

export interface Note { kind: 'err' | 'info'; text: string }

// 조작 하나의 결과를 화면 안내로 바꾼다. null = 안내 없음(지운다).
export function noteFor(op: DiagramOp, r: ActionResponse): Note | null {
  if (!r.ok) return { kind: 'err', text: friendly(r.error ?? '할 수 없는 조작이오.') };
  if (r.ended) return null;
  if (op.op === 'submit' && r.result?.correct === false) return { kind: 'err', text: wrongSubmitNote(r.view) };
  if (op.op === 'give_up') return { kind: 'info', text: `힌트 ${r.view.stage}/4 — ${r.view.instruction ?? r.result?.instruction ?? '도식을 조금 더 보여 주었소.'}` };
  return null;
}

// 서버 오류 문장을 학생에게 보이는 말투로 다듬는다(뜻은 그대로)
export function friendly(err: string): string {
  const m = /^'(.+)' 칸은 '(.+)' 칸에 이을 수 없다$/.exec(err);
  if (m) return `'${m[1]}' 칸은 '${m[2]}' 칸에 이을 수 없소. 화살표는 딸린 칸에서 그 칸이 뒷받침하는 칸으로 잇는다오.`;
  const map: Record<string, string> = {
    '이어질 수 없는 이음': '그 두 칸은 이을 수 없소(같은 칸이거나 이미 이었소).',
    '이음이 모두 주어졌다': '이제 화살표는 모두 주어졌소. 빈 칸에 글귀만 넣으면 되오.',
    '칸이 모두 주어졌다': '이제 칸은 모두 주어졌소. 빈 칸에 글귀만 넣으면 되오.',
    '주어진 칸은 지울 수 없다': '주어진 칸은 지울 수 없소.',
    '주어진 글귀는 바꿀 수 없다': '주어진 글귀는 바꿀 수 없소.',
    '주어진 이음은 지울 수 없다': '주어진 화살표는 지울 수 없소.',
    '수업이 이미 끝났다': '수업이 이미 끝났소.',
  };
  return map[err] ?? err;
}
