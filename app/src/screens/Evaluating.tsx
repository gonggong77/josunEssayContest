// 답안 제출 → 평가(평가 LLM, 지금은 목업) → 과거시험은 결과, 서당은 훈장님 첫 등장
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/backend';
import { getConfig } from '../api/config';
import { memoSessionId, submitMemo } from '../api/services';
import { clearMemos, getDraft, handoff, markGwageoDone, memoKey, removeDraft, setDraft } from '../store';
import { isClosed } from '../data/gwageoWeek';
import { ErrorBox, Screen } from '../components/ui';
import EvaluatingView from '../components/EvaluatingView';
import SeodangSteps from '../components/SeodangSteps';

export default function Evaluating() {
  const nav = useNavigate();
  const [err, setErr] = useState<string | null>(null);
  const ran = useRef(false);
  const subId = useRef<string | null>(null);
  const [d] = useState(getDraft);
  // 마감 뒤에는 새로 제출할 수 없다(마감 전에 낸 글의 '다시 시도'는 막지 않는다)
  const [late] = useState(() => d?.source === 'gwageo' && !!d.week && isClosed(d.week));
  const run = async () => {
    if (!d) { nav('/', { replace: true }); return; }
    setErr(null);
    try {
      if (!subId.current) {
        const r = await api().submit({ student_id: getConfig().studentId, source: d.source, input_method: d.inputMethod, topic: { id: d.topic.id, text: d.topic.text }, text: d.text, eval_json: null, parent_id: null });
        subId.current = r.submission_id;
        clearMemos(memoKey(d));
        submitMemo(memoSessionId(d.source, d.topic.id)).catch(() => {}); // 메모봇 세션(메모·횟수) 삭제
        removeDraft(d);
      }
      if (d.source === 'gwageo') { markGwageoDone(d.topic.id, subId.current); nav(`/result/${subId.current}`, { replace: true }); return; }
      const t = await api().startSession(subId.current);
      handoff.turn = t;
      nav(`/hunjang/${t.session_id}`, { replace: true });
    } catch (e) { setErr((e as Error).message); }
  };
  useEffect(() => { if (!ran.current) { ran.current = true; if (late) nav('/', { replace: true }); else run(); } }, []); // eslint-disable-line
  return (
    <Screen title={d && d.source !== 'gwageo' ? '서당' : '평가'} sun sub={d && d.source !== 'gwageo' ? <SeodangSteps step={2} /> : undefined}>
      <EvaluatingView kind={d?.source === 'gwageo' ? 'gwageo' : 'seodang'} error={!!err}>
        {err && <div style={{ width: '100%' }}><ErrorBox error={err} onRetry={run} /><button className="btn light sm" style={{ marginTop: 10 }} onClick={() => { if (subId.current) nav('/history', { replace: true }); else { if (d) setDraft(d); nav('/write', { replace: true }); } }}>{subId.current ? '글 제출 이력으로' : '글로 돌아가기'}</button></div>}
      </EvaluatingView>
    </Screen>
  );
}
