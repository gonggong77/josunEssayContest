// B2: 서버(6유형 칸 모델) 응답으로 도식 화면을 그리면 죽지 않아야 한다.
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToString } from 'react-dom/server';
import { load, close, fixture } from './_vite.mjs';

after(close);

async function render(view) {
  const { default: DiagramBoard } = await load('/src/components/DiagramBoard.tsx');
  return renderToString(React.createElement(DiagramBoard, { lessonId: 'g_test', initial: view, onEnded() {}, onClose() {} })).replace(/<!-- -->/g, '');
}

test('B2: 서버 시작 화면(stage 0)을 그린다 — 입장 칸, 칸 놓기 목록, 힌트 0/4', async () => {
  const { view } = await fixture('lesson_stage0');
  const html = await render(view);
  assert.match(html, /동물원은 유지해야 한다/);   // 처음 주어진 칸(필자 입장)
  assert.match(html, /필자 입장/);
  assert.match(html, /근거/);                      // 놓을 수 있는 칸
  assert.match(html, /힌트 0\/4/);
});

test('B2: 끝난 수업(g_00000001, 19칸·14이음)도 그린다', async () => {
  const { view } = await fixture('lesson_g_00000001_ended');
  const html = await render(view);
  assert.match(html, /시설을 고치면 된다/);
  assert.match(html, /뒷받침/);
});

test('B2: 힌트 1단계 화면을 그린다', async () => {
  const { view } = await fixture('give_up_1');
  const html = await render(view);
  assert.match(html, /힌트 1\/4/);
});

test('N6: 끝난 수업(stage 4)에서는 "잘 모르겠어요 · 힌트 4" 버튼을 보이지 않는다', async () => {
  const { view } = await fixture('lesson_g_00000001_ended');
  const html = await render(view);
  assert.doesNotMatch(html, /잘 모르겠어요 · 힌트 4/);
  assert.match(html, /도식 수업을 마쳤어요/);
});

test('N6: 마지막 힌트(stage 3) 버튼은 답을 모두 보여 준다고 알린다', async () => {
  const { view } = await fixture('give_up_1');
  const html = await render({ ...view, stage: 3, can_build: false });
  assert.match(html, /답 보기/);
  assert.doesNotMatch(html, /잘 모르겠어요 · 힌트 4/);
});
