// U4: 10자 미만이면 왜 못 내는지 알려 준다
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { load, close } from './_vite.mjs';

after(close);

test('U4: 10자 미만이면 제출을 막는 이유를 돌려준다', async () => {
  const { submitBlockReason } = await load('/src/screens/writeRules.ts');
  assert.match(submitBlockReason(''), /답안을 써야/);
  assert.match(submitBlockReason('짧은 글.'), /10자 이상.*지금 4자/);
  assert.equal(submitBlockReason('열 글자가 넘는 글을 썼어요'), null);
});
