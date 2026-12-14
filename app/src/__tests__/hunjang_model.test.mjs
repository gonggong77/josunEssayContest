// U5(재평가 뒤 평가 카드), U6(스승 말이 늦게 뜸)
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { load, close } from './_vite.mjs';

after(close);
const M = () => load('/src/screens/hunjangModel.ts');
const S = (item, score) => ({ item, area: '표현', score, label: '', measured: true });

test('U5: 재평가 뒤에는 위쪽 평가 카드가 새 점수를 보인다', async () => {
  const { panelScores } = await M();
  const first = [S('문법의 정확성', 0)];
  const turn = { ui: { mode: 'reevaluated', before: first, after: [S('문법의 정확성', 3)], new_submission_id: 'sub_2' } };
  const p = panelScores(first, turn, null);
  assert.equal(p.scores[0].score, 3);
  assert.equal(p.submissionId, 'sub_2');
  assert.equal(p.revised, true);
  // 재평가 뒤 대화가 이어져 ui가 바뀌어도 기억해 둔 새 평가를 쓴다
  const p2 = panelScores(first, { ui: { mode: 'chat' } }, { after: [S('문법의 정확성', 3)], subId: 'sub_2' });
  assert.equal(p2.scores[0].score, 3);
  assert.equal(panelScores(first, { ui: { mode: 'chat' } }, null).scores[0].score, 0);
});

test('U6: 서버 답의 첫 스승 말은 바로, 이어지는 말도 1.2초 안에 뜬다', async () => {
  const { revealDelay } = await M();
  const long = { id: 'm', speaker: 'expression', speaker_name: '', text: '가'.repeat(400) };
  assert.equal(revealDelay(long, true), 0);
  assert.ok(revealDelay(long, false) <= 1200);
  // 훈장님 말(200자) 다음 표현 스승 말(400자): 합쳐도 1.2초 안
  const hj = { ...long, speaker: 'hunjang', text: '나'.repeat(200) };
  assert.ok(revealDelay(hj, true) + revealDelay(long, false) <= 1200);
});
