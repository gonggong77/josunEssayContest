// 서당 진행 단계: 논제 › 글쓰기 › 수업 › 끝 (Figma '서당 진행 단계'와 같은 모양). 지난 단계 ✓, 현재 단계는 빨간 알약.
import { Fragment } from 'react';

const STEPS = ['논제', '글쓰기', '수업', '끝'] as const;
export type SeodangStep = 1 | 2 | 3 | 4;

export default function SeodangSteps({ step }: { step: SeodangStep }) {
  return (
    <ol className="steps" aria-label={`서당 진행 단계: ${STEPS.length}단계 중 ${step}단계 ${STEPS[step - 1]}`}>
      {STEPS.map((s, i) => {
        const n = i + 1;
        const state = n < step ? 'done' : n === step ? 'now' : 'todo';
        return (
          <Fragment key={s}>
            {i > 0 && <li className="sep" aria-hidden="true">›</li>}
            <li className={state} aria-current={state === 'now' ? 'step' : undefined}>
              <span className="num">{state === 'done' ? '✓' : n}</span>{s}
            </li>
          </Fragment>
        );
      })}
    </ol>
  );
}
