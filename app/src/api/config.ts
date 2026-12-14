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

export function getConfig(): AppConfig {
  try { return { ...DEFAULT, ...JSON.parse(localStorage.getItem(KEY) || '{}') }; } catch { return DEFAULT; }
}
export function setConfig(c: Partial<AppConfig>) {
  localStorage.setItem(KEY, JSON.stringify({ ...getConfig(), ...c }));
}

// 설정 화면 맨 아래 한 줄(QA 12/14 U1: 서버 모드인데 '평가 LLM 연결 전(목업 평가)'로 보였다)
export function evalModeLabel(mode: AppConfig['mode']) {
  return mode === 'server' ? '서버 모드 · 평가 LLM으로 평가' : '휴대폰 목업 모드 · 목업 평가(서버 없이 시연용)';
}
