// 앱 설정. 휴대폰에 저장되며 [설정] 화면에서 바꾼다.
export interface AppConfig {
  mode: 'local' | 'server';      // local = 휴대폰 안 목업으로만 동작, server = 훈장님 FastAPI 서버 호출
  serverUrl: string;             // 예: http://192.168.0.10:8000
  aiServerUrl: string;           // 문제생성·메모봇·OCR AI 서버(hayoung/server). mode==='server'일 때만 부름
  studentId: string;
  studentName: string;
  mockScenario: 'many' | 'example'; // 로컬 목업 평가: many=수업이 여러 개 열리도록, example=평가JSON예시 그대로
}

const KEY = 'josun.config.v1';
const DEFAULT: AppConfig = { mode: 'server', serverUrl: 'http://210.94.172.166:8000', aiServerUrl: 'http://210.94.172.166:8001', studentId: 'stu_001', studentName: '유생', mockScenario: 'many' };

export const AUTH_KEY = 'josun.auth.v1';
const GUEST_KEY = 'josun.guest.v1';

function stored(): AppConfig {
  try { return { ...DEFAULT, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return DEFAULT; }
}
/** 서버 모드인데 로그인 안 함 = 손님. 손님은 임시 학생 ID로 바로 쓰고, 앱을 끄면 그 ID와 기록이 사라진다 */
export const isGuest = () => stored().mode === 'server' && !localStorage.getItem(AUTH_KEY);
/** 사람마다 따로인 기기 저장(임시저장·응시 표시·메모): 손님은 앱을 끄면 지워지는 sessionStorage */
export const userStorage = (): Storage => (isGuest() ? sessionStorage : localStorage);

function guest(): Pick<AppConfig, 'studentId' | 'studentName'> {
  try { const g = JSON.parse(sessionStorage.getItem(GUEST_KEY) || 'null'); if (g?.studentId) return g; } catch { /* 새로 만든다 */ }
  const g = { studentId: `guest_${Date.now().toString(36)}${Math.random().toString(36).slice(2, 8)}`, studentName: '손님' };
  sessionStorage.setItem(GUEST_KEY, JSON.stringify(g));
  return g;
}
/** 손님의 임시 ID·기록을 버린다(로그아웃 뒤 새 손님으로 시작) */
export function resetGuest() { sessionStorage.clear(); }

export function getConfig(): AppConfig {
  const c = stored();
  return isGuest() ? { ...c, ...guest() } : c;
}
/** 바꿀 칸만 넘긴다. 손님의 이름·ID는 sessionStorage에만 두고 기기 설정에는 남기지 않는다 */
export function setConfig(c: Partial<AppConfig>) {
  const { studentId, studentName, ...rest } = c;
  const next = { ...stored(), ...rest };
  const guestNow = next.mode === 'server' && !localStorage.getItem(AUTH_KEY);
  if (guestNow) sessionStorage.setItem(GUEST_KEY, JSON.stringify({ ...guest(), ...(studentId !== undefined && { studentId }), ...(studentName !== undefined && { studentName }) }));
  else Object.assign(next, studentId !== undefined && { studentId }, studentName !== undefined && { studentName });
  localStorage.setItem(KEY, JSON.stringify(next));
}

// 설정 화면 맨 아래 한 줄(QA 12/14 U1: 서버 모드인데 '평가 LLM 연결 전(목업 평가)'로 보였다)
export function evalModeLabel(mode: AppConfig['mode']) {
  return mode === 'server' ? '서버 모드 · 평가 LLM으로 평가' : '휴대폰 목업 모드 · 목업 평가(서버 없이 시연용)';
}
