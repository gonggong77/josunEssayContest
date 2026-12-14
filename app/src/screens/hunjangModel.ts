// 훈장님 화면의 순수 계산(테스트: src/__tests__/hunjang_model.test.mjs)
import type { ChatMessage, Score, TurnResponse } from '../api/types';

// U5: 글을 고쳐 다시 평가받았으면 위쪽 "내 평가 결과"는 새 평가를 보인다.
// 서버 GET /seodang/sessions/{id}의 scores는 처음 평가(세션의 eval_json) 그대로라, 재평가 결과(ui.after, ui.new_submission_id)를 쓴다.
export function panelScores(first: Score[], turn: TurnResponse | null, lastReeval: { after: Score[]; subId?: string } | null) {
  const after = turn?.ui.after?.length ? { after: turn.ui.after, subId: turn.ui.new_submission_id } : lastReeval;
  return after ? { scores: after.after, submissionId: after.subId, revised: true } : { scores: first, submissionId: undefined, revised: false };
}

// U6: 스승 말을 띄우기 전 기다리는 시간(ms). 서버 답을 기다리는 동안 이미 '입력 중'을 보여 줬으므로,
// 새로 받은 묶음의 첫 말은 바로 띄우고, 그 뒤 말만 짧게(글 길이에 따라 0.4~1.2초) 사이를 둔다.
// 예전: 말마다 0.6~2.2초 → 훈장님 말 뒤 표현 스승 말이 4초 넘게 늦게 떴다(QA 12/14 U6).
export function revealDelay(m: ChatMessage, firstOfBatch: boolean) {
  if (m.speaker === 'student' || firstOfBatch) return 0;
  return Math.min(1200, 400 + m.text.length * 6);
}
