// 훈장님 서버 API 명세 v1 (hyeonkyeong/hunjang/API.md)과 같은 모양의 타입.
// 평가 JSON 안쪽은 평가 LLM 형식(한국어 키) 그대로 둔다.

export type Area = '표현' | '구성' | '내용';
export type Source = 'seodang' | 'gwageo';
export type InputMethod = 'typed' | 'ocr';

export interface Evidence {
  문장: number;
  인용: string;
  판정: string;
  이유: string;
  [k: string]: unknown;
}

export interface EvalItem {
  이름: string;
  영역: Area;
  score: number;
  measured: boolean;
  근거: Evidence[];
  [k: string]: unknown;
}

export interface EvalJson {
  schema_version: string;
  논제: { id: string; text: string };
  답안: { text: string; 글자수: number; 문장?: { i: number; text: string }[] };
  항목: EvalItem[];
  영역: Record<Area, { 평균: number }>;
  한줄평: { 표현: string; 구성: string; 내용: string; 전반: string };
  [k: string]: unknown;
}

export interface Score {
  item: string;
  area: Area;
  score: number;
  label: string;
  measured: boolean;
}

export interface Topic {
  id: string;
  text: string;
  category?: string;
  length?: number; // 제시 분량(자)
}

export interface SubmitRequest {
  student_id: string;
  source: Source;
  input_method: InputMethod;
  topic: { id: string; text: string };
  text: string;
  eval_json: EvalJson | null;
  parent_id: string | null;
}

export interface SubmitResponse {
  submission_id: string;
  created_at: string;
  eval_json: EvalJson;
  scores: Score[];
  evaluator: string;
}

export interface SubmissionSummary {
  submission_id: string;
  parent_id: string | null;
  kind: 'original' | 'revision';
  source: Source;
  input_method: InputMethod;
  topic_text: string;
  text_preview: string;
  created_at: string;
  area_avg: Record<Area, number>;
  can_take_to_seodang: boolean;
}

export interface SubmissionDetail extends SubmissionSummary {
  text: string;
  topic?: { id: string; text: string };
  eval_json: EvalJson;
  scores?: Score[];
}

export type Speaker = 'hunjang' | 'expression' | 'structure' | 'manuscript' | 'student';

export interface ChatMessage {
  id: string;
  speaker: Speaker;
  speaker_name: string;
  text: string;
  ts?: string;
}

export type Phase = 'ready' | 'lesson' | 'choosing' | 'structure_lesson' | 'revision_offered' | 'ended';

export interface Candidate {
  item: string;
  area: Area;
  score: number;
  label: string;
}

export interface UiState {
  mode: 'chat' | 'confirm_start' | 'choose_items' | 'structure_lesson' | 'revision_offer' | 'reevaluated' | 'ended';
  confirm_label?: string; // confirm_start: 학생이 눌러 첫 수업을 시작하는 버튼 글
  candidates?: Candidate[];
  lesson_id?: string;
  view?: DiagramView;
  essay_text?: string;
  before?: Score[];
  after?: Score[];
  new_submission_id?: string;
}

export interface LessonPlanEntry {
  lesson_id: string;
  teacher: Speaker;
  teacher_name: string;
  items: string[];
  status: 'pending' | 'active' | 'done' | string;
}

export interface TurnResponse {
  session_id: string;
  phase: Phase;
  persona: Speaker;
  messages: ChatMessage[];
  ui: UiState;
  lesson_plan: { mode: 'required' | 'choice' | 'perfect'; lessons: LessonPlanEntry[] } | null;
  scores: Score[];
  submission_id?: string;
}

// ---- 구성 스승 도식 수업: 6유형 칸 모델 (hyeonkyeong/hunjang/hunjang/structure_teacher.py LessonSession.view, 12/10 d1ba502부터) ----
export type DiagramType = 'summary' | 'compare' | 'cause_effect' | 'rebuttal' | 'problem_solving' | 'argument';

// 이 유형에 놓을 수 있는 칸(순서 = 템플릿 순서). links_to: 이 칸에서 화살표로 이을 수 있는 칸
export interface Slot {
  role: string;
  label: string;
  anchor: boolean;
  links_to: string[];
}

export interface Piece {
  pid: string;
  role: string;
  role_label: string;
  text: string | null;
  role_locked: boolean;   // 처음부터 또는 힌트로 주어진 칸(지울 수 없음)
  text_locked: boolean;   // 주어진 글귀(바꿀 수 없음)
  tag?: string | null;
}

export interface DiagramView {
  stage: number;                 // 힌트 단계 0~4
  type: DiagramType | string;
  type_label: string;
  relation?: string | null;
  instruction: string | null;
  slots: Slot[];
  pieces: Piece[];
  edges: { from: string; to: string; locked: boolean }[];
  options: string[];
  missing: { role: string; role_label: string }[];  // 자네 글에 없는 자리(퍼즐에서 뺌)
  can_build?: boolean;           // 칸 놓기·잇기를 할 수 있는 단계(0, 1)
}

export interface LessonResult {
  ending: 'perfect' | 'normal' | string;
  hints_used: number;
  solved_by_student: boolean;
  attempts: number;
  message: string;
  type?: string;
  missing_roles?: string[];
}

export interface LessonInfo {
  lesson_id: string;
  session_id: string;
  teacher_name: string;
  ended: boolean;
  view: DiagramView;
  result?: LessonResult | null;
}

export type DiagramOp =
  | { op: 'place_slot'; args: { role: string } }
  | { op: 'remove_piece'; args: { pid: string } }
  | { op: 'put_text'; args: { pid: string; text: string } }
  | { op: 'clear_text'; args: { pid: string } }
  | { op: 'connect' | 'disconnect'; args: { a: string; b: string } }
  | { op: 'submit' | 'give_up'; args?: Record<string, never> };

// place_slot → {pid}, submit/give_up → {ended, correct, stage, instruction, result}
export interface ActionResult {
  pid?: string;
  ended?: boolean;
  correct?: boolean | null;
  stage?: number;
  instruction?: string | null;
  result?: LessonResult | null;
}

export interface ActionResponse {
  ok: boolean;
  result: ActionResult | null;
  view: DiagramView;
  ended: boolean;
  error: string | null;
  turn: TurnResponse | null;
}

// 항목 점수 0~3 → 동·은·금·옥 마패(예전 하·중·상·최상)
export const LABELS = ['동패', '은패', '금패', '옥패'] as const;
export const scoreLabel = (s: number) => LABELS[Math.max(0, Math.min(3, Math.round(s)))];
