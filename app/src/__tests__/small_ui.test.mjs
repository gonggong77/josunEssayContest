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
