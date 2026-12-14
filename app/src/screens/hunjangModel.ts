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

// U6(2차, QA 12/15): 맞춤법 검사·도식 변환이 끼는 차례는 POST가 10~14초 걸리는데, 앞 말(훈장님 넘김 말)은 2초쯤에 이미 서버에 있다.
// 서버 GET /seodang/sessions/{id}는 세션 잠금 없이 LangGraph 체크포인트를 읽으므로 도는 중에도 끝난 단계의 말을 준다.
// 그래서 POST가 도는 동안 GET을 짧은 간격으로 불러 이미 들어온 말을 먼저 보이고, POST 응답은 id로 중복 없이 합친다.
export const POLL_MS = 1500;

// 화면 목록에 서버 말을 합친다. 같은 id는 한 번만. 서버가 학생 말을 돌려주면 화면에 먼저 붙여 둔 임시 말풍선(local_)을 그것으로 바꾼다.
export function mergeMessages(cur: ChatMessage[], incoming: ChatMessage[]): ChatMessage[] {
  const have = new Set(cur.map(m => m.id));
  const added = incoming.filter(m => !have.has(m.id));
  if (!added.length) return cur;
  const echoed = new Set(added.filter(m => m.speaker === 'student').map(m => m.text.trim()));
  const kept = cur.filter(m => !(m.id.startsWith('local_') && echoed.has(m.text.trim())));
  return [...kept, ...added];
}

// post()가 끝날 때까지 ms마다 poll()을 불러 onPoll(그때까지의 말 전체)을 부른다. post가 끝나면 더 부르지 않는다.
export async function sendWithPolling<T>(post: () => Promise<T>, poll: () => Promise<{ messages: ChatMessage[] }>, onPoll: (msgs: ChatMessage[]) => void, ms = POLL_MS): Promise<T> {
  let done = false;
  const p = post().finally(() => { done = true; });
  (async () => {
    while (!done) {
      await new Promise(r => setTimeout(r, ms));
      if (done) break;
      try { const t = await poll(); if (!done) onPoll(t.messages); } catch { /* 중간 GET 실패는 무시(POST 응답이 오면 다 보인다) */ }
    }
  })();
  return p;
}
