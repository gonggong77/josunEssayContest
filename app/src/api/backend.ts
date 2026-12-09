// 앱이 쓰는 백엔드 함수 모음. 설정의 mode에 따라 훈장님 FastAPI 서버(http) 또는 휴대폰 안 목업(local)으로 보낸다.
// 두 구현은 hyeonkyeong/hunjang/API.md v1과 같은 모양을 돌려준다.
import type { ActionResponse, DiagramOp, LessonInfo, SubmissionDetail, SubmissionSummary, SubmitRequest, SubmitResponse, TurnResponse } from './types';
import { getConfig } from './config';
import { httpBackend } from './http';
import { localBackend } from './local/localBackend';

export interface Backend {
  health(): Promise<boolean>;
  submit(req: SubmitRequest): Promise<SubmitResponse>;
  listSubmissions(studentId: string): Promise<SubmissionSummary[]>;
  getSubmission(id: string): Promise<SubmissionDetail>;
  startSession(submissionId: string): Promise<TurnResponse>;
  getSession(id: string): Promise<TurnResponse>;
  sendMessage(id: string, text: string, selected?: string[]): Promise<TurnResponse>;
  revision(id: string, text: string): Promise<TurnResponse>;
  leave(id: string): Promise<TurnResponse>;
  getLesson(id: string): Promise<LessonInfo>;
  lessonAction(id: string, op: DiagramOp): Promise<ActionResponse>;
}

export function api(): Backend {
  return getConfig().mode === 'server' ? httpBackend : localBackend;
}
