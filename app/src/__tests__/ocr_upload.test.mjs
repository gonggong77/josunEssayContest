// B3: OCR로 보내는 사진을 줄이지 않는다(2000px로 줄이면 한 줄이 통째로 빠짐). 시험 사진 T3_1.jpg(3000×4000).
import { test, after } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';
import { load, close } from './_vite.mjs';

after(close);
const T3 = 'C:/josunEssayContest/hayoung/ocr/page/data/t3';

// JPEG SOF에서 가로·세로 읽기
function jpegSize(buf) {
  let i = 2;
  while (i < buf.length) {
    if (buf[i] !== 0xff) { i++; continue; }
    const m = buf[i + 1], len = buf.readUInt16BE(i + 2);
    if (m >= 0xc0 && m <= 0xcf && ![0xc4, 0xc8, 0xcc].includes(m)) return { h: buf.readUInt16BE(i + 5), w: buf.readUInt16BE(i + 7) };
    i += 2 + len;
  }
  return null;
}

for (const n of [1, 2, 3, 4, 5]) {
  const path = `${T3}/T3_${n}.jpg`;
  test(`B3: T3_${n}.jpg는 원본 그대로(픽셀 크기 유지) 보낸다`, { skip: !existsSync(path) }, async () => {
    const { encodeForOcr } = await load('/src/api/services.ts');
    const bytes = readFileSync(path);
    const file = new File([bytes], `T3_${n}.jpg`, { type: 'image/jpeg' });
    const b64 = await encodeForOcr(file);
    assert.match(b64, /^data:image\/jpeg;base64,/);
    const sent = Buffer.from(b64.split(',')[1], 'base64');
    const a = jpegSize(bytes), b = jpegSize(sent);
    assert.deepEqual(b, a);                         // 긴 변 4000 등 원본 크기 그대로
    assert.ok(Math.max(b.w, b.h) >= 4000);
    assert.ok(b64.length < 20 * 1024 * 1024);       // 서버 /ocr 한도 20MB 안
  });
}

test('B3: 큰 파일만 품질을 낮추고, 크기는 줄이지 않는다(계획)', async () => {
  const { ocrUploadPlan } = await load('/src/api/services.ts');
  assert.deepEqual(ocrUploadPlan({ type: 'image/jpeg', size: 200_000 }), { kind: 'raw' });
  assert.deepEqual(ocrUploadPlan({ type: 'image/png', size: 5_000_000 }), { kind: 'raw' });
  const big = ocrUploadPlan({ type: 'image/jpeg', size: 30_000_000 });
  assert.equal(big.kind, 'reencode');
  const heic = ocrUploadPlan({ type: 'image/heic', size: 3_000_000 });
  assert.equal(heic.kind, 'reencode');
  const { ocrCanvasSize } = await load('/src/api/services.ts');
  assert.deepEqual(ocrCanvasSize(3000, 4000), { w: 3000, h: 4000 });
  assert.deepEqual(ocrCanvasSize(6120, 8160), { w: 6120, h: 8160 });   // 50MP 휴대폰 사진도 그대로
  assert.deepEqual(ocrCanvasSize(9000, 12000), { w: 6144, h: 8192 });  // 캔버스 한계 때문에만 긴 변 8192로
});

test('U7: 서버가 자신 없는 글자 정보를 주지 않으면 빨간 글자 안내를 숨긴다', async () => {
  const { uncertainFrom, ocrNotice } = await load('/src/api/services.ts');
  const none = uncertainFrom(undefined, '가나다');
  assert.deepEqual(none, []);
  assert.doesNotMatch(ocrNotice(none), /빨갛게/);
  const some = uncertainFrom([1, 99, -1, 'x'], '가나다');
  assert.deepEqual(some, [1]);
  assert.match(ocrNotice(some), /빨갛게/);
});
