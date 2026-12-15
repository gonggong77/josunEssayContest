// U1(설정 맨 아래 문구), U2(인트로 뒤 돌아갈 주소)
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { load, close } from './_vite.mjs';

after(close);

test('U1: 설정 맨 아래 문구가 모드에 맞다', async () => {
  const { evalModeLabel } = await load('/src/api/config.ts');
  assert.doesNotMatch(evalModeLabel('server'), /목업|연결 전/);
  assert.match(evalModeLabel('server'), /평가 LLM/);
  assert.match(evalModeLabel('local'), /목업/);
});

test('U2: 새로고침 뒤 인트로가 끝나면 원래 보던 주소로', async () => {
  const { afterIntroHash } = await load('/src/introReturn.ts');
  assert.equal(afterIntroHash('#/settings'), '/settings');
  assert.equal(afterIntroHash('#/hunjang/s_123'), '/hunjang/s_123');
  assert.equal(afterIntroHash(''), '/');
  assert.equal(afterIntroHash('#/evaluating'), '/');   // 다시 열면 답안을 또 내므로
  assert.equal(afterIntroHash('#/ocr'), '/');
});

test('과거시험 메인: 책문을 제시문·문제로 나누고, 회차를 한자로 쓴다', async () => {
  const { splitChaekmun, hanjaNum } = await load('/src/data/gwageoWeek.ts');
  const { WEEKLY_CHAEKMUN } = await load('/src/data/sample.ts');
  for (const t of WEEKLY_CHAEKMUN) {
    const { passage, question } = splitChaekmun(t.text);
    assert.ok(passage && question, `${t.round}회 제시문·문제가 둘 다 있어야`);
    assert.doesNotMatch(passage + question, /\[제시문\]|\[문제\]/);
  }
  assert.deepEqual(splitChaekmun('그냥 문제'), { passage: '', question: '그냥 문제' });
  assert.equal(hanjaNum(1), '一');
  assert.equal(hanjaNum(10), '十');
  assert.equal(hanjaNum(23), '二十三');
  assert.equal(hanjaNum(72), '七十二');
  assert.equal(hanjaNum(105), '百五');
});
