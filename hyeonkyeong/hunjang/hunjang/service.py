"""서당 세션 관리: 앱 요청 → 그래프 한 턴 → 앱 응답(TurnResponse). API(api/app.py)와 골든셋 검사가 같이 쓴다."""
import logging
import os
import threading
import uuid
from pathlib import Path

from . import config, diagram_key, display_names, evaljson, llm_evaluator, mock_evaluator, rubric
from . import structure_teacher as st_teacher
from .graph import build_graph, now
from .history import History
from .llm import make_llm

log = logging.getLogger("hunjang")


class ServiceError(Exception):
    def __init__(self, status, detail):
        super().__init__(detail)
        self.status, self.detail = status, detail


class Runtime:
    """한 '판'(설정+프롬프트+모델)으로 돌아가는 훈장님. 세션들의 그래프와 도식 수업을 가진다."""

    def __init__(self, params=None, db_path=None):
        self.params = params or config.load_params()
        self.llm = make_llm(self.params)
        self.lessons = {}            # 구성 스승 도식 수업 {gid: {...}}
        self.graph = build_graph(self)
        db = db_path or self.params["저장"]["이력_DB"]
        if db != ":memory:" and not Path(db).is_absolute():
            db = config.ROOT / db
        self.history = History(db)
        self.sessions = {}           # {session_id: {"submission_id", "created_at", "lock"}}

    # ---------- 판 정보(계보) ----------
    def version(self):
        p = self.params
        m = p["모델"]
        return {"hunjang_version": p.get("판이름"), "prompt_version": p["프롬프트"]["버전"],
                "prompt_hash": config.prompt_hash(p["프롬프트"]["버전"]), "llm_backend": m["backend"], "tool_mode": m.get("tool_mode"),
                "model": getattr(self.llm, "model", None), "adapter": m.get("adapter"), "params_hash": config.params_hash(p),
                "diagram_key": self._diagram_version(),
                "registry": {"name": p["추적"]["등록이름"], "alias": p.get("_registry_alias"), "version": p.get("_registry_version"),
                             "run_id": p.get("_registry_run")},
                "service_overrides": p.get("_service_overrides"),
                # 컨테이너로 띄웠을 때(4090 Compose) 이미지 태그와 코드 커밋. nohup으로 띄우면 None (계보 다섯 번호의 하나)
                "image_tag": os.environ.get("IMAGE_TAG"), "git_sha": os.environ.get("GIT_SHA")}

    def _diagram_version(self):
        c = diagram_key.settings(self.params)
        b = diagram_key.resolve_backend(self.params)
        return {"backend": b, "model": c["model"] if b == "claude" else None, "prompt_version": c["프롬프트"],
                "prompt_hash": config.file_hash(config.prompt_path("diagram_key", c["프롬프트"]))}

    # ---------- 답안 ----------
    def _evaluate(self, topic, text):
        """평가 JSON이 없을 때 서버가 만든다. params 평가.backend 또는 환경 변수 HUNJANG_EVALUATOR: mock | llm.
        llm 이 실패하면(Ollama 꺼짐 등) 목업으로 대신하고 evaluator 에 "mock(llm 실패)"를 적는다."""
        backend = os.environ.get("HUNJANG_EVALUATOR") or (self.params.get("평가") or {}).get("backend", "mock")
        tid = topic.get("id") or "T-mock"
        if backend == "llm":
            try:
                return llm_evaluator.evaluate(topic.get("text", ""), text, tid, self.params), "llm"
            except Exception as e:  # noqa: BLE001  평가가 안 돼도 앱 흐름은 이어지게 한다
                log.error("평가 LLM 실패, 목업으로 대신: %s", e)
                return mock_evaluator.evaluate(topic.get("text", ""), text, tid), "mock(llm 실패)"
        return mock_evaluator.evaluate(topic.get("text", ""), text, tid), "mock"

    def submit(self, student_id, source, input_method, topic, text, eval_json=None, parent_id=None):
        evaluator = "given"
        if eval_json is None:
            eval_json, evaluator = self._evaluate(topic, text)
        probs = evaljson.validate(eval_json)
        if probs:
            raise ServiceError(422, "평가 JSON 형식 오류: " + "; ".join(probs[:5]))
        try:
            sub_id, created = self.history.add(student_id, source, input_method, topic, text, eval_json, evaluator, parent_id)
        except ValueError as e:
            raise ServiceError(400, str(e))
        return {"submission_id": sub_id, "created_at": created, "eval_json": eval_json,
                "scores": rubric.item_scores(eval_json), "evaluator": evaluator}

    # ---------- 세션 ----------
    def _cfg(self, session_id):
        return {"configurable": {"thread_id": session_id}, "recursion_limit": 80}

    def _state(self, session_id):
        if session_id not in self.sessions:
            raise ServiceError(404, "없는 세션입니다.")
        return self.graph.get_state(self._cfg(session_id)).values

    def _turn(self, session_id, user_content=None, extra=None, event_msgs=None):
        s = self.sessions[session_id]
        with s["lock"]:
            before = len(self._state(session_id).get("messages", []))
            inp = dict(extra or {}, steps=0, yielded=False)
            msgs = list(event_msgs or [])
            if user_content is not None:
                msgs.append({"id": f"m_{before + len(msgs) + 1:04d}", "role": "user", "content": user_content, "ts": now()})
            inp["messages"] = msgs
            self.graph.invoke(inp, self._cfg(session_id))
            st = self._state(session_id)
        return self._response(session_id, st, st["messages"][before:])

    def start(self, submission_id):
        try:
            sub = self.history.get(submission_id)
        except KeyError:
            raise ServiceError(404, "없는 답안입니다.")
        if sub["source"] != "seodang":
            raise ServiceError(403, "과거시험 답안은 서당에 가져갈 수 없습니다.")
        session_id = "s_" + uuid.uuid4().hex[:8]
        self.sessions[session_id] = {"submission_id": sub["submission_id"], "student_id": sub["student_id"],
                                     "created_at": now(), "lock": threading.Lock(), "topic": {"id": sub["topic_id"], "text": sub["topic_text"]}}
        init = {"session_id": session_id, "persona": "hunjang", "phase": "lesson", "plan": None, "active_lesson": None,
                "done_lessons": [], "ui": {"mode": "chat"}, "eval_json": sub["eval_json"], "reeval_json": None,
                "answer_key": None, "answer_key_failed": False, "manuscript_unavailable": False, "structure_result": None}
        return self._turn(session_id, "[알림] 학생이 답안을 내고 평가 JSON이 나왔다. 서당 수업을 시작하라.", extra=init)

    def message(self, session_id, text="", selected_items=None):
        st = self._state(session_id)
        phase = st.get("phase")
        if phase in ("structure_lesson", "ended"):
            raise ServiceError(409, "지금은 말할 수 없습니다(" + ("구성 스승 도식 수업 중" if phase == "structure_lesson" else "서당이 끝남") + ").")
        if selected_items is not None:
            if phase != "choosing":
                raise ServiceError(409, "지금은 항목을 고를 때가 아닙니다.")
            content = "[선택] " + (", ".join(selected_items) if selected_items else "(없음)")
        else:
            if not (text or "").strip():
                raise ServiceError(400, "text가 비었습니다.")
            content = text.strip()[:2000]
        extra = {"phase": "lesson", "ui": {"mode": "chat"}} if phase == "ready" else None   # 학생이 '네' → 수업 시작
        return self._turn(session_id, content, extra=extra)

    def revision(self, session_id, text, eval_json=None):
        st = self._state(session_id)
        if st.get("phase") != "revision_offered":
            raise ServiceError(409, "글 고치기는 수업이 모두 끝난 뒤에만 할 수 있습니다.")
        s = self.sessions[session_id]
        orig = self.history.get(s["submission_id"])
        # 12/15 N7: 고친 글은 앱에서 타자로 낸 것이다(손글씨 글을 고쳐도 'ocr'을 물려받지 않는다)
        new = self.submit(orig["student_id"], orig["source"], "typed", s["topic"], text, eval_json,
                          parent_id=s["submission_id"])
        return self._turn(session_id, "[알림] 재평가: 학생이 고친 글을 다시 평가받았다. report_reevaluation 으로 결과를 확인하고 알려 준 뒤 마친다.",
                          extra={"reeval_json": new["eval_json"], "reeval_submission_id": new["submission_id"]})

    def leave(self, session_id):
        st = self._state(session_id)
        if st.get("phase") == "ended":
            raise ServiceError(409, "이미 끝난 서당입니다.")
        if st.get("phase") == "structure_lesson":   # 도식 수업 도중 나가기
            for g in self.rt_lessons_of(session_id):
                g["ended"] = True
        return self._turn(session_id, "[알림] 서당 나가기: 학생이 서당을 나가려 한다. 작별하고 end_class 로 마친다.",
                          extra={"persona": "hunjang", "phase": "lesson" if st.get("phase") == "structure_lesson" else st.get("phase")})

    def rt_lessons_of(self, session_id):
        return [g for g in self.lessons.values() if g["session_id"] == session_id]

    def get(self, session_id):
        st = self._state(session_id)
        r = self._response(session_id, st, st["messages"])
        r["submission_id"] = self.sessions[session_id]["submission_id"]
        r["created_at"] = self.sessions[session_id]["created_at"]
        return r

    # ---------- 구성 스승 도식 수업 ----------
    def make_answer_key(self, topic, sentences):
        """도식 정답지 생성(Claude Sonnet 또는 목업). tools.make_diagram_answer_key 가 부른다."""
        return diagram_key.make_answer_key(topic, sentences, self.params)

    def lesson_view(self, gid):
        g = self.lessons.get(gid)
        if not g:
            raise ServiceError(404, "없는 도식 수업입니다.")
        return {"lesson_id": gid, "session_id": g["session_id"], "teacher_name": display_names.DISPLAY_NAME["structure"], "ended": g["ended"],
                "view": self._view(g), "result": st_teacher.result_json(g["session"].result),
                "answer_key": g["session"].key if g["ended"] else None}   # 끝난 뒤에만 정답지 전체(문장 번호·칸 밖 내용 포함)

    @staticmethod
    def _view(g):
        v = g["session"].view()
        v["can_build"] = g["session"].hints_used in g["session"].FREE_BUILD_STAGES and not g["ended"]
        return v

    def lesson_action(self, gid, op, args):
        g = self.lessons.get(gid)
        if not g:
            raise ServiceError(404, "없는 도식 수업입니다.")
        if g["ended"]:
            raise ServiceError(409, "이미 끝난 도식 수업입니다.")
        s = g["session"]
        ops = {"place_slot": ("role",), "remove_piece": ("pid",), "put_text": ("pid", "text"), "clear_text": ("pid",),
               "connect": ("a", "b"), "disconnect": ("a", "b"), "submit": (), "give_up": ()}
        if op not in ops:
            raise ServiceError(400, f"없는 조작: {op}")
        try:
            out = getattr(s, op)(*[(args or {}).get(k) for k in ops[op]])
        except st_teacher.LessonError as e:
            return {"ok": False, "result": None, "view": self._view(g), "ended": False, "error": str(e), "turn": None}
        except KeyError as e:
            return {"ok": False, "result": None, "view": self._view(g), "ended": False, "error": f"없는 조각: {e}", "turn": None}
        result = {"pid": out} if op == "place_slot" else (
            {k: (st_teacher.result_json(v) if k == "result" else v) for k, v in out.items()} if isinstance(out, dict) else None)
        resp = {"ok": True, "result": result, "view": self._view(g), "ended": s.result is not None, "error": None, "turn": None}
        if s.result is not None:
            g["ended"] = True
            resp["answer_key"] = s.key
            r = st_teacher.result_json(s.result)
            sid_ = g["session_id"]
            st = self._state(sid_)
            n = len(st["messages"])
            closing = {"id": f"m_{n + 1:04d}", "role": "event", "speaker": "structure", "content": r["message"], "ts": now()}
            resp["turn"] = self._turn(
                sid_, f"[알림] 구성 스승 수업 끝: 유형={s.key['type_label']}, ending={r['ending']}, 힌트 {r['hints_used']}번, "
                      f"제출 {r['attempts']}번, 학생이 스스로 맞힘={r['solved_by_student']}, "
                      f"글에 없던 칸={', '.join(r['missing_roles']) or '없음'}. 결과를 짚어 주고 complete_lesson 으로 이 수업을 끝낸다.",
                extra={"persona": "hunjang", "phase": "lesson", "structure_result": r, "ui": {"mode": "chat"}},
                event_msgs=[closing])
        return resp

    # ---------- 응답 ----------
    def _response(self, session_id, st, new_msgs):
        out = []
        for m in new_msgs:
            if m["role"] in ("assistant", "event") and (m.get("content") or "").strip():
                sp = m.get("speaker", "hunjang")
                # 화면 이름(12/15): 앱으로 내보낼 때만 바꾼다. 저장된 대화·모델 입력은 옛 이름 그대로(display_names.py)
                out.append({"id": m["id"], "speaker": sp, "speaker_name": display_names.DISPLAY_NAME.get(sp, sp),
                            "text": display_names.rename_teachers(m["content"]), "ts": m.get("ts")})
            elif m["role"] == "user" and not m["content"].startswith("["):
                out.append({"id": m["id"], "speaker": "student", "speaker_name": "학생", "text": m["content"], "ts": m.get("ts")})
        plan = st.get("plan")
        lp = None
        if plan:
            lp = {"mode": plan["mode"], "lessons": [{"lesson_id": l["lesson_id"], "teacher": l["teacher"],
                                                     "teacher_name": display_names.DISPLAY_NAME[l["teacher"]], "items": l["items"],
                                                     "status": l.get("status", "pending")} for l in plan.get("lessons", [])]}
        return {"session_id": session_id, "phase": st.get("phase"), "persona": st.get("persona"), "messages": out,
                "ui": st.get("ui") or {"mode": "chat"}, "lesson_plan": lp, "scores": rubric.item_scores(st["eval_json"])}
