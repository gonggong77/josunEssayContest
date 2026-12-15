// 훈장님 FastAPI 서버 호출 (hyeonkyeong/hunjang/API.md v1)
import type { Backend } from './backend';
import type { SubmissionDetail, SubmissionSummary } from './types';
import { getConfig } from './config';
import { getAuth } from './auth';

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) { super(message); this.status = status; }
}

const EVAL_TIMEOUT_MS = 30 * 60 * 1000;

export async function call<T>(method: string, path: string, body?: unknown, timeoutMs = 120000): Promise<T> {
  const base = getConfig().serverUrl.replace(/\/+$/, '');
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), timeoutMs);
  try {
    const res = await fetch(base + path, {
      method,
      headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...(getAuth() ? { Authorization: `Bearer ${getAuth()!.token}` } : {}) },
      body: body ? JSON.stringify(body) : undefined,
      signal: ctrl.signal,
    });
    const data = await res.json().catch(() => ({}));
    if (!res.ok) throw new ApiError(res.status, (data && (data as { detail?: unknown }).detail && typeof (data as { detail: unknown }).detail === 'string') ? (data as { detail: string }).detail : `서버 오류 (${res.status})`);
    return data as T;
  } catch (e) {
    if (e instanceof ApiError) throw e;
    if ((e as Error).name === 'AbortError') throw new ApiError(0, '서버 응답이 너무 늦습니다. 잠시 뒤 다시 시도해 주세요.');
    throw new ApiError(0, '서버에 연결할 수 없습니다. [설정]에서 서버 주소를 확인하거나 목업 모드로 바꿔 주세요.');
  } finally { clearTimeout(t); }
}

export const httpBackend: Backend = {
  async health() { try { return !!(await call<{ ok: boolean }>('GET', '/health', undefined, 5000)).ok; } catch { return false; } },
  // 평가 LLM이 글 한 편을 평가하는 데 몇 분 걸릴 수 있어 제출·재평가는 제한 시간을 길게 둔다
  submit: req => call('POST', '/submissions', req, EVAL_TIMEOUT_MS),
  async listSubmissions(sid) { return (await call<{ submissions: SubmissionSummary[] }>('GET', `/students/${encodeURIComponent(sid)}/submissions`)).submissions; },
  async getSubmission(id) {
    const d = await call<Record<string, unknown>>('GET', `/submissions/${id}`);
    // 응답 모양 차이를 흡수한다(topic 객체 또는 topic_text)
    const topic = (d.topic as { id: string; text: string } | undefined) ?? { id: '', text: String(d.topic_text ?? '') };
    return { ...(d as unknown as SubmissionDetail), topic, topic_text: topic.text, text: String(d.text ?? '') };
  },
  startSession: submissionId => call('POST', '/seodang/sessions', { submission_id: submissionId }),
  getSession: id => call('GET', `/seodang/sessions/${id}`),
  sendMessage: (id, text, selected) => call('POST', `/seodang/sessions/${id}/messages`, selected ? { text, selected_items: selected } : { text }),
  revision: (id, text) => call('POST', `/seodang/sessions/${id}/revision`, { text, eval_json: null }, EVAL_TIMEOUT_MS),
  leave: id => call('POST', `/seodang/sessions/${id}/leave`, {}),
  getLesson: id => call('GET', `/lessons/${id}`),
  lessonAction: (id, op) => call('POST', `/lessons/${id}/actions`, { op: op.op, args: op.args ?? {} }),
};
