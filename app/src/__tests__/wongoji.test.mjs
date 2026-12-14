// U3: 원고지에서 쉼표·마침표가 줄 첫 칸에 오면 앞 줄 끝 칸에 붙여 쓴다(원고지 규칙).
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { load, close } from './_vite.mjs';

after(close);
const W = () => load('/src/components/Wongoji.tsx');
// 들여쓰기 1칸 + 19자 = 20칸이 꽉 찬 뒤 쉼표
const LINE = '가'.repeat(19);

test('U3: 줄 첫 칸에 올 쉼표는 앞 줄 끝 칸에 붙는다', async () => {
  const { layout } = await W();
  const cells = layout(LINE + ',나다', 0);
  assert.equal(cells[19].ch, '가,');        // 첫 줄 끝 칸에 '가'와 쉼표가 함께
  assert.equal(cells[20].ch, '나');         // 둘째 줄 첫 칸은 글자
  const m = layout(LINE + '.', 0);
  assert.equal(m[19].ch, '가.');
  assert.equal(m.length, 20);
});

test('U3: 줄 가운데의 문장부호는 그대로 한 칸', async () => {
  const { layout } = await W();
  const cells = layout('가나, 다라.', 0);
  assert.deepEqual(cells.slice(0, 7).map(c => c.ch), ['', '가', '나', ',', '', '다', '라']);
});

test('U3: 글자 수는 서버(wongoji.py)와 같은 규칙 그대로(붙여 쓴 부호도 한 칸으로 센다)', async () => {
  const { wongojiCount } = await W();
  assert.equal(wongojiCount(LINE + ',나다'), 23);   // 서버 wongoji_count와 같은 값
  assert.equal(wongojiCount(LINE + '.'), 21);
});
