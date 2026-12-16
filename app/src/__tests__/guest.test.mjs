// 처음 온 사람은 로그인 없이 손님(임시 학생 ID)으로 쓰고, 앱을 끄면(sessionStorage가 비면) 그 ID와 기기 기록이 사라진다
import { test, after, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { load, close } from './_vite.mjs';

after(close);
beforeEach(async () => { await load('/src/api/config.ts'); localStorage.clear(); sessionStorage.clear(); });

test('손님: 임시 ID로 시작하고 앱을 끄면 ID·응시 표시가 사라진다', async () => {
  const cfg = await load('/src/api/config.ts');
  const st = await load('/src/store.ts');
  assert.equal(cfg.isGuest(), true);
  const id = cfg.getConfig().studentId;
  assert.match(id, /^guest_/);
  assert.equal(cfg.getConfig().studentId, id); // 켜 있는 동안은 같은 ID
  cfg.setConfig({ studentName: '길동' });
  assert.equal(cfg.getConfig().studentName, '길동');
  assert.ok(!(localStorage.getItem('josun.config.v1') ?? '').includes(id)); // 기기 설정에는 남기지 않는다
  st.markGwageoDone('t1', 'sub_1');
  assert.deepEqual(st.gwageoDone(), { t1: 'sub_1' });
  sessionStorage.clear(); // 앱 끄기
  assert.notEqual(cfg.getConfig().studentId, id);
  assert.deepEqual(st.gwageoDone(), {});
});

test('로그인하면 계정 ID와 기기 저장을 쓰고, 로그아웃하면 새 손님이 된다', async () => {
  const cfg = await load('/src/api/config.ts');
  const st = await load('/src/store.ts');
  const auth = await load('/src/api/auth.ts');
  localStorage.setItem(cfg.AUTH_KEY, JSON.stringify({ token: 't', student_id: 'usr_9', display_name: '철수', username: 'cs' }));
  cfg.setConfig({ studentId: 'usr_9', studentName: '철수' });
  assert.equal(cfg.isGuest(), false);
  assert.equal(cfg.getConfig().studentId, 'usr_9');
  st.markGwageoDone('t2', 'sub_2');
  sessionStorage.clear(); // 앱을 꺼도 로그인한 사람 기록은 남는다
  assert.deepEqual(st.gwageoDone(), { t2: 'sub_2' });
  auth.logout();
  assert.equal(cfg.isGuest(), true);
  assert.match(cfg.getConfig().studentId, /^guest_/);
  assert.deepEqual(st.gwageoDone(), {});
});

test('휴대폰 목업 모드는 손님이 아니다', async () => {
  const cfg = await load('/src/api/config.ts');
  cfg.setConfig({ mode: 'local' });
  assert.equal(cfg.isGuest(), false);
  assert.equal(cfg.getConfig().studentId, 'stu_001');
});
