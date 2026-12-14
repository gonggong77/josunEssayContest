// B2: 도식 화면 안내 문구, 그리고 휴대폰 목업 도식(로컬 LessonSession)이 서버와 같은 칸 모델로 도는지.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { load, close, fixture } from './_vite.mjs';

after(close);
const model = () => load('/src/components/diagramModel.ts');
const local = () => load('/src/api/local/diagram.ts');

test('B2: 틀린 제출(서버는 correct:false만 줌)에도 안내를 띄운다', async () => {
  const { noteFor } = await model();
  const r = await fixture('submit_wrong');
  const n = noteFor({ op: 'submit' }, r);
  assert.equal(n?.kind, 'err');
  assert.match(n.text, /아직 맞지 않소/);
  assert.match(n.text, /빈 칸 1개/);          // 학생이 놓은 '결론' 칸이 비어 있음
  assert.match(n.text, /보기 18개/);
});

test('B2: 틀린 연결에는 서버가 준 안내를 보인다', async () => {
  const { noteFor } = await model();
  const r = await fixture('connect_error');
  const n = noteFor({ op: 'connect', args: { a: 'stu1', b: 'n1' } }, r);
  assert.equal(n?.kind, 'err');
  assert.match(n.text, /'결론' 칸은 '필자 입장' 칸에 이을 수 없소/);
});

test('B2: 힌트를 받으면 단계와 지시를 보인다', async () => {
  const { noteFor } = await model();
  const r = await fixture('give_up_1');
  const n = noteFor({ op: 'give_up' }, r);
  assert.equal(n?.kind, 'info');
  assert.match(n.text, /힌트 1\/4/);
});

test('B2: 끝난 수업(19칸)을 이음에 따라 나무로 늘어놓는다 — 입장이 뿌리, 근거가 그 아래', async () => {
  const { buildTree, linkTargets } = await model();
  const { view } = await fixture('lesson_g_00000001_ended');
  const roots = buildTree(view);
  assert.equal(roots[0].piece.role, 'stance');
  assert.ok(roots[0].children.every(c => c.piece.role === 'reason'));
  const count = ns => ns.reduce((s, n) => s + 1 + count(n.children), 0);
  assert.equal(count(roots), view.pieces.length);   // 빠지거나 겹친 칸이 없다
  // 근거 칸은 입장 칸에만 이을 수 있다
  const support = view.pieces.find(p => p.role === 'support');
  assert.ok(linkTargets(view, support.pid).every(p => p.role === 'reason'));
});

test('B2: 순환하는 이음도 무한 반복 없이 그린다', async () => {
  const { buildTree } = await model();
  const v = { slots: [{ role: 'cause', label: '원인', anchor: false, links_to: ['cause'] }], pieces: [
    { pid: 'a', role: 'cause', role_label: '원인', text: 'A', role_locked: false, text_locked: false },
    { pid: 'b', role: 'cause', role_label: '원인', text: 'B', role_locked: false, text_locked: false }],
    edges: [{ from: 'a', to: 'b', locked: false }, { from: 'b', to: 'a', locked: false }] };
  const roots = buildTree(v);
  assert.equal(roots.length, 1);
});

test('F16: 목업 도식은 서버와 같은 view 모양(칸 모델)을 낸다', async () => {
  const { LessonSession } = await local();
  const { answer_key } = await fixture('lesson_g_00000001_ended');
  const server = (await fixture('lesson_stage0')).view;
  const v = new LessonSession(answer_key, 1).view();
  assert.deepEqual(Object.keys(v).sort(), Object.keys(server).sort());
  assert.deepEqual(v.slots, server.slots);
  assert.deepEqual(v.pieces, server.pieces);
  assert.deepEqual([...v.options].sort(), [...server.options].sort());
  assert.equal(v.instruction, server.instruction);
  assert.equal(v.can_build, true);
});

test('F16: 목업 도식 — 틀린 연결은 서버와 같은 문장으로 막는다', async () => {
  const { LessonSession } = await local();
  const { answer_key } = await fixture('lesson_g_00000001_ended');
  const s = new LessonSession(answer_key, 1);
  const pid = s.placeSlot('conclusion');
  assert.throws(() => s.connect(pid, 'n1'), /'결론' 칸은 '필자 입장' 칸에 이을 수 없다/);
  assert.deepEqual(s.submit(), { ended: false, correct: false, stage: 0, instruction: null, result: null });
});

test('F16: 목업 도식 — 스스로 다 맞히면 perfect, 힌트 4번이면 normal로 끝난다', async () => {
  const { LessonSession } = await local();
  const { SAMPLE_ANSWER_KEY: key } = await load('/src/data/sample.ts');
  const s = new LessonSession(key);
  const pid = {};
  for (const n of key.nodes) pid[n.id] = s.pieces.has(n.id) ? n.id : s.placeSlot(n.role);
  for (const n of key.nodes) if (!s.pieces.get(pid[n.id]).text) s.putText(pid[n.id], n.text);
  for (const e of key.edges) s.connect(pid[e.from], pid[e.to]);
  const r = s.submit();
  assert.equal(r.ended, true);
  assert.equal(r.result.ending, 'perfect');

  const t = new LessonSession(key);
  for (let i = 1; i <= 3; i++) assert.equal(t.giveUp().stage, i);
  const last = t.giveUp();
  assert.equal(last.ended, true);
  assert.equal(last.result.ending, 'normal');
  assert.equal(t.view().pieces.filter(p => p.text).length, key.nodes.length);
});
