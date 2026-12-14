// 글 고치기 화면의 메모봇 세션(QA 12/15 N1). 글쓰기 화면(Write.tsx)처럼 그 글의 source·논제로 세션 id를 만들고
// 논제를 problem으로 넣어 시작한다. 예전에는 세션 없이 학생 공통 '<학생ID>:memo'로 물어 논제를 모른 채 답했고(음서 → 음란한 책),
// 학생의 모든 글이 같은 메모·횟수를 나눠 썼다.
import type { MemoSession } from '../components/Memo';
import { memoSessionId } from '../api/services';

export function reviseMemoSession(d: { submission_id: string; source: string; topic?: { id?: string; text?: string } | null; topic_text?: string }): MemoSession {
  const source = d.source === 'gwageo' ? 'gwageo' : 'seodang';
  return {
    id: memoSessionId(source, d.topic?.id || d.submission_id),
    mode: source,
    problem: d.topic?.text || d.topic_text || '',
  };
}
