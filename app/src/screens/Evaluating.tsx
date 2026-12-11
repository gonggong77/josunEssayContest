// 답안 제출 → 평가(평가 LLM, 지금은 목업) → 과거시험은 결과, 서당은 훈장님 첫 등장
import { useEffect, useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { api } from '../api/backend';
import { getConfig } from '../api/config';
import { memoSessionId, submitMemo } from '../api/services';
import { clearMemos, getDraft, handoff, markGwageoDone, memoKey, removeDraft, setDraft } from '../store';
import { isClosed } from '../data/gwageoWeek';
import { ErrorBox, Screen } from '../components/ui';

export default function Evaluating() {
  const nav = useNavigate();
  const [step, setStep] = useState(0);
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
        setStep(0);
        const r = await api().submit({ student_id: getConfig().studentId, source: d.source, input_method: d.inputMethod, topic: { id: d.topic.id, text: d.topic.text }, text: d.text, eval_json: null, parent_id: null });
        subId.current = r.submission_id;
        clearMemos(memoKey(d));
        submitMemo(memoSessionId(d.source, d.topic.id)).catch(() => {}); // 메모봇 세션(메모·횟수) 삭제
        removeDraft(d);
      }
      setStep(1);
      if (d.source === 'gwageo') { markGwageoDone(d.topic.id, subId.current); nav(`/result/${subId.current}`, { replace: true }); return; }
      setStep(2);
      const t = await api().startSession(subId.current);
      handoff.turn = t;
      nav(`/hunjang/${t.session_id}`, { replace: true });
    } catch (e) { setErr((e as Error).message); }
  };
  useEffect(() => { if (!ran.current) { ran.current = true; if (late) nav('/', { replace: true }); else run(); } }, []); // eslint-disable-line
  const steps = d?.source === 'gwageo' ? ['답안을 받았어요', '표현·구성·내용 평가 중', '등급과 상위 % 계산'] : ['답안을 받았어요', '표현·구성·내용 평가 중', '훈장님께 평가지를 전하는 중'];
  return (
    <Screen title="평가" sun>
      <div style={{ display: 'grid', placeItems: 'center', gap: 18, marginTop: 80 }}>
        {!err && <div className="spinner" style={{ width: 48, height: 48, borderWidth: 4 }} />}
        <h2 className="serif" style={{ margin: 0 }}>글을 평가하고 있어요</h2>
        <div className="card" style={{ width: '100%' }}>
          {steps.map((s, i) => <div key={s} className={`stepline ${i < step + 1 ? 'done' : i === step + 1 ? 'now' : 'todo'}`}>{s}</div>)}
        </div>
        {err && <div style={{ width: '100%' }}><ErrorBox error={err} onRetry={run} /><button className="btn light sm" style={{ marginTop: 10 }} onClick={() => { if (subId.current) nav('/history', { replace: true }); else { if (d) setDraft(d); nav('/write', { replace: true }); } }}>{subId.current ? '답안 제출 이력으로' : '글로 돌아가기'}</button></div>}
      </div>
    </Screen>
  );
}
