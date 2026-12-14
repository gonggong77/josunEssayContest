// 평가중 화면: 과거시험 답안 · 서당 첫 답안 · 서당 수업 뒤 고친 글을 평가하는 동안 보여 준다.
// 실제 진행 단계와 상관없이 문구를 몇 초마다 바꿔 가며 기다리는 시간을 채운다.
import { useEffect, useState, type ReactNode } from 'react';

export type EvalKind = 'gwageo' | 'seodang' | 'revision';

const TITLE: Record<EvalKind, string> = {
  gwageo: '시관이 답안을 채점하고 있어요',
  seodang: '훈장님이 글을 읽고 계세요',
  revision: '훈장님이 고친 글을 다시 보고 계세요',
};

// 첫 문구는 한 번만 보이고, 끝까지 가면 두 번째 문구부터 다시 돈다.
const LINES: Record<EvalKind, string[]> = {
  gwageo: [
    '시관이 답안지를 받아 들었어요',
    '시관이 글을 한 줄 한 줄 훑어보고 있어요',
    '표현이 매끄러운지 살피는 중이에요',
    '글의 짜임새를 따져 보고 있어요',
    '주장과 근거가 탄탄한지 견주어 보는 중이에요',
    '붓을 들어 점수를 매기고 있어요',
    '다른 선비들의 답안과 견주어 보고 있어요',
    '서당 개도 숨죽이고 결과를 기다리는 중…',
  ],
  seodang: [
    '훈장님이 글을 받아 드셨어요',
    '훈장님이 헛기침을 한 번 하셨어요',
    '훈장님이 글을 훑어보고 계세요',
    '문장을 소리 내어 읽어 보시는 중이에요',
    '글의 뼈대를 짚어 보고 계세요',
    '생각이 글에 잘 담겼는지 살피고 계세요',
    '서당 개도 옆에서 같이 공부 중이에요',
    '오늘 무엇을 가르칠지 궁리하고 계세요',
  ],
  revision: [
    '훈장님이 고친 글을 받아 드셨어요',
    '처음 글과 나란히 펼쳐 보고 계세요',
    '달라진 문장을 하나하나 짚어 보고 계세요',
    '수업에서 배운 것이 잘 담겼는지 살피는 중이에요',
    '서당 개도 고친 글이 궁금한가 봐요',
    '다시 점수를 매기고 계세요',
  ],
};

const INTERVAL_MS = 2600;

export default function EvaluatingView({ kind, error, children }: {
  kind: EvalKind;
  /** 오류가 나면 문구를 멈추고 아래 children(오류 상자·버튼)을 보여 준다 */
  error?: boolean;
  children?: ReactNode;
}) {
  const lines = LINES[kind];
  const [i, setI] = useState(0);
  useEffect(() => {
    if (error) return;
    const t = setInterval(() => setI(n => (n + 1 < lines.length ? n + 1 : 1)), INTERVAL_MS);
    return () => clearInterval(t);
  }, [error, lines.length]);
  return (
    <div style={{ display: 'grid', placeItems: 'center', gap: 18, marginTop: 80 }}>
      {!error && <div className="spinner" style={{ width: 48, height: 48, borderWidth: 4 }} />}
      <h2 className="serif" style={{ margin: 0, textAlign: 'center' }}>{error ? '평가하다가 문제가 생겼어요' : TITLE[kind]}</h2>
      {!error && (
        <div className="card" style={{ width: '100%', textAlign: 'center', minHeight: 24 }} aria-live="polite">
          <div key={i} className="serif" style={{ animation: 'fade .6s', fontSize: 15 }}>{lines[i]}</div>
        </div>
      )}
      {!error && <div className="small" style={{ color: 'var(--ink3)' }}>잠시만 기다려 주세요</div>}
      {children}
    </div>
  );
}
