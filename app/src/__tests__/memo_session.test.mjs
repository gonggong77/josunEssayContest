// N1: 글 고치기 화면의 메모봇이 학생 공통 기본 세션('<학생ID>:memo')을 쓰고 논제(problem) 없이 묻던 문제
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import React from 'react';
import { renderToString } from 'react-dom/server';
import { load, close } from './_vite.mjs';

after(close);

test('N1: 세션 정보가 아직 없으면 학생 공통 기본 세션으로 묻지 않는다(준비 전엔 질문 막음)', async () => {
  const { useMemos } = await load('/src/components/Memo.tsx');
  const { getConfig } = await load('/src/api/config.ts');
  let got;
  const Probe = () => { got = useMemos('revise|s_1', null); return null; };
  renderToString(React.createElement(Probe));
  assert.notEqual(got.sessionId, `${getConfig().studentId}:memo`);
  assert.equal(got.sessionId, null);
});

test('N1: 글 고치기 메모봇 세션은 그 글의 source·논제로 만들고 논제를 problem으로 넣는다', async () => {
  const { reviseMemoSession } = await load('/src/screens/reviseMemo.ts');
  const { memoSessionId } = await load('/src/api/services.ts');
  const s = reviseMemoSession({ submission_id: 'sub_9', source: 'seodang', topic: { id: 'T-7', text: '음서 제도는 공정했는가?' } });
  assert.equal(s.id, memoSessionId('seodang', 'T-7'));   // 글쓰기 화면(Write.tsx)과 같은 세션
  assert.equal(s.mode, 'seodang');
  assert.equal(s.problem, '음서 제도는 공정했는가?');
  // 논제 id가 비어 있으면 답안 id로(다른 글과 섞이지 않게)
  const t = reviseMemoSession({ submission_id: 'sub_9', source: 'seodang', topic: { id: '', text: '논제' } });
  assert.equal(t.id, memoSessionId('seodang', 'sub_9'));
});

test('N1: 답안을 못 불러올 때도 학생 공통 세션이 아니라 이 수업만의 세션', async () => {
  const { reviseMemoSession } = await load('/src/screens/reviseMemo.ts');
  const { getConfig } = await load('/src/api/config.ts');
  const s = reviseMemoSession({ submission_id: 'revise_s_x', source: 'seodang', topic: null });
  assert.notEqual(s.id, `${getConfig().studentId}:memo`);
  assert.match(s.id, /revise_s_x$/);
});
