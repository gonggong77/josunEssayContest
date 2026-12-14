// 인트로가 끝난 뒤 돌아갈 주소(QA 12/14 U2: 새로고침하면 보던 화면 대신 첫 화면으로 갔다).
// 평가 중(/evaluating)은 다시 열면 답안을 또 내므로, 사진(/ocr)은 고른 사진이 없으므로 첫 화면으로 간다.
const NO_RETURN = ['/evaluating', '/ocr'];

export function afterIntroHash(initialHash: string): string {
  const path = initialHash.replace(/^#/, '') || '/';
  if (!path.startsWith('/') || NO_RETURN.some(p => path === p || path.startsWith(p + '?'))) return '/';
  return path;
}
