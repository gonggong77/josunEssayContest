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

// ---- U6(2차): 맞춤법 검사·도식 변환이 끼는 긴 차례 ----
// 가짜 서버: POST(sendMessage)는 늦게 끝나고, 그사이 GET(getSession)에는 훈장님 넘김 말이 먼저 들어와 있다.
function fakeServer({ postMs = 300, midAt = 60 } = {}) {
  const t0 = Date.now();
  const base = [{ id: 'm_0001', speaker: 'hunjang', speaker_name: '훈장님', text: '처음 말' }];
  const student = { id: 'm_0002', speaker: 'student', speaker_name: '학생', text: '네' };
  const mid = { id: 'm_0003', speaker: 'hunjang', speaker_name: '훈장님', text: '표현 스승을 모셔 오겠네.' };
  const late = { id: 'm_0004', speaker: 'expression', speaker_name: '표현 스승', text: '맞춤법을 보겠소.' };
  return {
    async getSession() {
      const el = Date.now() - t0;
      return { session_id: 's', messages: el >= midAt ? [...base, student, mid] : [...base, student], ui: { mode: 'chat' } };
    },
    sendMessage: () => new Promise(r => setTimeout(() => r({ session_id: 's', messages: [student, mid, late], ui: { mode: 'chat' } }), postMs)),
  };
}

test('U6: POST가 도는 동안 GET으로 이미 들어온 말을 먼저 보이고, 응답 뒤에도 같은 말이 두 번 나오지 않는다', async () => {
  const { sendWithPolling, mergeMessages } = await M();
  const srv = fakeServer();
  let list = [{ id: 'm_0001', speaker: 'hunjang', speaker_name: '훈장님', text: '처음 말' }, { id: 'local_1', speaker: 'student', speaker_name: '나', text: '네' }];
  const seenBeforePost = [];
  let postDone = false;
  const t = await sendWithPolling(
    () => srv.sendMessage('s', '네').then(r => { postDone = true; return r; }),
    () => srv.getSession('s'),
    msgs => { list = mergeMessages(list, msgs); if (!postDone) seenBeforePost.push(list.map(m => m.id)); },
    25,
  );
  // POST가 끝나기 전에 훈장님 넘김 말(m_0003)이 화면 목록에 들어왔다
  assert.ok(seenBeforePost.some(ids => ids.includes('m_0003')), JSON.stringify(seenBeforePost));
  list = mergeMessages(list, t.messages);
  const ids = list.map(m => m.id);
  assert.deepEqual(ids, ['m_0001', 'm_0002', 'm_0003', 'm_0004']);   // 중복 없음, 임시 학생 말은 서버 것으로 바뀜
});

test('U6: POST가 끝나면 더 묻지 않는다', async () => {
  const { sendWithPolling } = await M();
  let gets = 0;
  await sendWithPolling(() => new Promise(r => setTimeout(() => r({ messages: [] }), 60)), async () => { gets++; return { messages: [] }; }, () => {}, 20);
  const after = gets;
  await new Promise(r => setTimeout(r, 80));
  assert.equal(gets, after);
});
