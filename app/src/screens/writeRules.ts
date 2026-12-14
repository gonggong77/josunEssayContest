// 글쓰기 화면 제출 규칙(QA 12/14 U4: 제출 버튼이 왜 꺼졌는지 알려 준다)
export const MIN_CHARS = 10; // 공백을 뺀 글자 수

export function submitBlockReason(text: string): string | null {
  const n = text.replace(/\s/g, '').length;
  if (n >= MIN_CHARS) return null;
  if (n === 0) return `원고지에 답안을 써야 낼 수 있어요(공백 빼고 ${MIN_CHARS}자 이상).`;
  return `공백을 빼고 ${MIN_CHARS}자 이상 써야 낼 수 있어요. 지금 ${n}자예요.`;
}
