// 테스트 도우미: Vite로 .ts/.tsx 모듈을 불러온다(SSR 모드).
// 실행(app 폴더에서): node --test "src/__tests__/*.test.mjs"   (폴더만 주는 node --test src/__tests__/ 는 이 노드 버전에서 안 됨)
import { createServer } from 'vite';
import { fileURLToPath } from 'node:url';
import path from 'node:path';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
let server;

export async function load(mod) {
  if (!server) {
    // 브라우저 전역(window·localStorage·sessionStorage)을 흉내 낸다
    if (!globalThis.window) globalThis.window = globalThis;
    if (!globalThis.location) globalThis.location = new URL('http://localhost/');
    const fakeStorage = () => {
      const m = new Map();
      return { getItem: k => (m.has(k) ? m.get(k) : null), setItem: (k, v) => m.set(k, String(v)), removeItem: k => m.delete(k), clear: () => m.clear() };
    };
    if (!globalThis.localStorage) globalThis.localStorage = fakeStorage();
    if (!globalThis.sessionStorage) globalThis.sessionStorage = fakeStorage(); // 손님(로그인 안 함) 기록
    server = await createServer({ root, configFile: path.join(root, 'vite.config.ts'), logLevel: 'error', server: { middlewareMode: true, hmr: false, ws: false }, appType: 'custom' });
  }
  return server.ssrLoadModule(mod);
}

export async function close() { if (server) { await server.close(); server = undefined; } }

export function fixture(name) {
  return import(`./fixtures/${name}.json`, { with: { type: 'json' } }).then(m => m.default);
}
