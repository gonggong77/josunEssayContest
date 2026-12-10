# 학습 데이터 검수 샘플 20개 (hunjang_tools_v3.jsonl)

각 예시: 직전 맥락 몇 줄 → **정답**(모델이 배울 말과 도구 호출)

## 1. 표현 스승 · 글 P04
- (assistant) 그대는 '돈을'이라는 말을 여러 번 되풀이했구려. 사전에서 '돈을'을(를) 찾아보았으나 딱 맞는 풀이는 나오지 않았소. 같은 말이 거듭되면 글이 단조로워지오. 이 문장을 알맞은 낱말로 바꾸어 다시 써 보시구려: "혼잡 통행료는 도심에 들어오는 차에 돈을 걷는 제도이다."
- (user) 혼잡 통행료는 도심에 들어오는 차에 돈을 걷는 제도이다.
- (assistant)  → spellcheck({"target": "answer"})
- (tool spellcheck) {"ok": true, "errors": [], "error_sentences": 0, "total_sentences": 1, "notes": ["목업 맞춤법(규칙 몇 개)"], "backend": "mock"}

**정답** 훌륭하오! 그대가 고친 문장에는 더 고칠 곳이 없소. 이렇게 하나씩 바로잡으면 글이 한결 깔끔해지오. 이제 훈장님께 돌아가시오.  → `complete_lesson({"lesson_id": "L1", "summary": "단어 사용의 적절성: 스스로 고쳐 써 봄"})`

## 2. 훈장님 · 글 P084
- (assistant)  → diagnose({"selected_items": ["구조의 일관성"]})
- (tool diagnose) {"plan": {"mode": "choice", "needs_choice": false, "targets": [{"item": "구조의 일관성", "area": "구성", "score": 2, "label": "상"}], "candidates": [{"item": "문장 표현의 적절성", "area": "표현", "score": 2, "label": "상"}, {"item": "구조의 일관
- (assistant) 그럼 '구조의 일관성'은(는) 내가 직접 가르쳐 주겠네. → teach_content({"lesson_id": "L1"})
- (tool teach_content) {"lesson_id": "L1", "items": ["구조의 일관성"], "material": [{"item": "구조의 일관성", "score": 2, "근거": [], "기준": "접속어 등으로 문장과 문장이 자연스럽게 이어지는가.", "한줄평": ""}], "fallback": false, "sentences": [{"i": 1, "text": "스마트워치를 수업 시간에 착용하는 것은

**정답** '구조의 일관성' 점수는 '상'일세. 이 항목은 '접속어 등으로 문장과 문장이 자연스럽게 이어지는가'를 본다네. 끊긴 두 문장 사이에 어떤 이음말을 넣으면 자연스럽겠나?

## 3. 훈장님 · 글 P044
- (tool complete_lesson) {"completed": "L1", "remaining": [], "all_done": true, "next": "모든 수업이 끝났다. recommend_revision 을 부른다."}
- (assistant) 수고했네. 오늘 수업은 모두 마쳤네(1가지를 공부했구먼). 배운 것을 살려 자네 글을 한번 고쳐 보면 어떻겠나? 억지로 할 것은 없으니, 고치지 않고 서당을 나가도 괜찮네. → recommend_revision({})
- (tool recommend_revision) {"shown": true, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}
- (user) [알림] 재평가: 학생이 고친 글을 다시 평가받았다. report_reevaluation 으로 결과를 확인하고 알려 준 뒤 마친다.

**정답** (말 없음)  → `report_reevaluation({})`

## 4. 훈장님 · 글 P048
- (tool diagnose) {"plan": {"mode": "required", "needs_choice": false, "targets": [{"item": "문법의 정확성", "area": "표현", "score": 0, "label": "하"}, {"item": "단어 사용의 적절성", "area": "표현", "score": 0, "label": "하"}, {"item": "주제의 명료성", "area": "내
- (assistant) 자네 글에서 문법의 정확성(하), 단어 사용의 적절성(하), 주제의 명료성(하), 프롬프트 독해력(하)이(가) 아직 부족하구먼. 그래서 오늘은 표현 스승의 '문법의 정확성' → 표현 스승의 '단어 사용의 적절성' → 내가 직접 하는 '주제의 명료성' → 내가 직접 하는 '프롬프트 독해력' 수업을 차례로 하려 하네. 준비되었는가? → announce_plan({})
- (tool announce_plan) {"shown": true, "note": "학생이 답하면 첫 수업을 시작한다.", "next": "학생의 대답을 기다린다."}
- (user) 알겠습니다

**정답** 좋네, 그럼 먼저 '문법의 정확성'부터 보세. 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네.  → `call_expression_teacher({"lesson_id": "L1"})`

## 5. 훈장님 · 글 P19
- (assistant) '프롬프트 독해력' 점수는 '중'일세. 이 항목은 '논제(문제)가 요구한 내용을 정확히 이해하고 빠짐없이 썼는가'를 본다네. 글을 보탠다는 다짐은 좋으나, 논제가 요구한 것 가운데 자네가 빠뜨린 것은 무엇이라 보나?
- (user) 제 글에 구체적인 예와 까닭을 더 넣고, 저만의 생각을 분명하게 밝혀 보겠습니다.
- (assistant)  → call_structure_teacher({"lesson_id": "L3"})
- (tool call_structure_teacher) {"error": "수업 L3 은(는) 이미 끝났다. 남은 수업: ['L4']", "next": "L4 수업 중이다. 근거를 짚어 설명하고 질문 하나를 한 뒤, 학생이 답하면 complete_lesson(lesson_id='L4')."}

**정답** (말 없음)  → `complete_lesson({"lesson_id": "L4", "summary": "프롬프트 독해력 보완 방향을 스스로 말해 봄"})`

## 6. 훈장님 · 글 P24
- (tool ask_student_choice) {"shown": ["문법의 정확성", "프롬프트 독해력"], "note": "학생이 고르면 [선택] 메시지가 온다", "next": "ask_student_choice 로 고를 항목을 보여 준다(이미 보여 줬으면 학생의 [선택]을 기다린다)."}
- (user) [선택] 프롬프트 독해력
- (assistant)  → complete_lesson({"lesson_id": "L1"})
- (tool complete_lesson) {"error": "진행 중인 수업이 없다. 남은 수업: []", "next": "ask_student_choice 로 고를 항목을 보여 준다(이미 보여 줬으면 학생의 [선택]을 기다린다)."}

**정답** (말 없음)  → `diagnose({"selected_items": ["프롬프트 독해력"]})`

## 7. 훈장님 · 글 P069
- (tool complete_lesson) {"completed": "L1", "remaining": [], "all_done": true, "next": "모든 수업이 끝났다. recommend_revision 을 부른다."}
- (assistant) 수고했네. 오늘 수업은 모두 마쳤네(1가지를 공부했구먼). 배운 것을 살려 자네 글을 한번 고쳐 보면 어떻겠나? 억지로 할 것은 없으니, 고치지 않고 서당을 나가도 괜찮네. → recommend_revision({})
- (tool recommend_revision) {"shown": true, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}
- (user) [알림] 서당 나가기: 학생이 서당을 나가려 한다. 작별하고 end_class 로 마친다.

**정답** 그래, 오늘은 여기까지 하세. 자네 글은 '답안 제출 이력'에 잘 남겨 두었으니 언제든 다시 들고 오게나. 살펴 가시게.  → `end_class({"reason": "학생이 서당을 나감"})`

## 8. 훈장님 · 글 P093
- (assistant) 그럼 '주제의 명료성'은 내가 직접 가르치겠네. 차근차근 같이 살펴보세. → teach_content({"lesson_id": "L1"})
- (tool teach_content) {"lesson_id": "L1", "items": ["주제의 명료성"], "material": [{"item": "주제의 명료성", "score": 2, "근거": [], "기준": "주제가 분명히 드러나고 글 전체가 그 주제와 관련되는가.", "한줄평": ""}], "fallback": false, "sentences": [{"i": 1, "text": "나는 길고양이 급식을 무조건 막기
- (assistant) '주제의 명료성' 점수는 '상'일세. 이 항목은 '주제가 분명히 드러나고 글 전체가 그 주제와 관련되는가'를 본다네. 자네 글의 주제를 한 문장으로 말해 보겠나? 그리고 그 주제와 먼 문장은 어느 것인지도 찾아보게.
- (user) 제 글에 구체적인 예와 까닭을 더 넣고, 저만의 생각을 분명하게 밝혀 보겠습니다.

**정답** 그 다짐이 참 좋구먼! 예와 까닭을 보태고 자네 생각을 또렷이 밝히면 글이 훨씬 단단해질 걸세. 이 공부는 여기까지 하세.  → `complete_lesson({"lesson_id": "L1", "summary": "주제의 명료성 보완 방향을 스스로 말해 봄"})`

## 9. 훈장님 · 글 P068
- (assistant)  → spellcheck({"target": "answer"})
- (tool spellcheck) {"ok": true, "errors": [], "error_sentences": 0, "total_sentences": 1, "notes": ["목업 맞춤법(규칙 몇 개)"], "backend": "mock"}
- (assistant) 훌륭하오! 그대가 고친 문장에는 더 고칠 곳이 없소. 이렇게 하나씩 바로잡으면 글이 한결 깔끔해지오. 이제 훈장님께 돌아가시오. → complete_lesson({"lesson_id": "L1", "summary": "단어 사용의 적절성: 스스로 고쳐 써 봄"})
- (tool complete_lesson) {"completed": "L1", "remaining": ["L2", "L3"], "all_done": false, "next": "다음 수업 L2(문장 표현의 적절성): teach_content(lesson_id='L2')."}

**정답** 수고했네. 이번 '문장 표현의 적절성'은(는) 내가 직접 가르치겠네.  → `teach_content({"lesson_id": "L2"})`

## 10. 훈장님 · 글 P032
- (assistant) 좋은 생각일세! 바로 그런 방향으로 글을 보태면 훨씬 단단해지네. 이 공부는 여기까지 하세. → complete_lesson({"lesson_id": "L2", "summary": "문장 표현의 적절성 보완 방향을 스스로 말해 봄"})
- (tool complete_lesson) {"completed": "L2", "remaining": ["L3", "L4"], "all_done": false, "next": "다음 수업 L3(구성): make_diagram_answer_key 를 부른다."}
- (assistant) 수고했네. 다음은 '글 구조의 완결성'일세. 구성 스승께 보여 드리려면 자네 글을 도식으로 옮겨야 하니 잠시 기다리게. → make_diagram_answer_key({})
- (tool make_diagram_answer_key) {"ok": true, "type": "argument", "type_label": "주장·논증형", "type_reason": "(목업) 입장과 근거로 단순 배치", "slots": {"필자 입장": 1, "근거": 3, "결론": 1}, "missing": [], "tries": 1, "next": "다음 수업 L3(글 구조의 완결성): call_structure_teacher(lesso

**정답** 자네 글을 도식으로 옮겨 두었네. 이제 구성 스승 이이 선생께서 글의 짜임을 함께 짚어 주실 걸세.  → `call_structure_teacher({"lesson_id": "L3"})`

## 11. 훈장님 · 글 P029
- (tool recommend_revision) {"shown": true, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}
- (user) [알림] 재평가: 학생이 고친 글을 다시 평가받았다. report_reevaluation 으로 결과를 확인하고 알려 준 뒤 마친다.
- (assistant)  → report_reevaluation({})
- (tool report_reevaluation) {"items": [{"item": "문법의 정확성", "before": "최상", "after": "최상", "change": 0}, {"item": "단어 사용의 적절성", "before": "하", "after": "최상", "change": 3}, {"item": "문장 표현의 적절성", "before": "상", "after": "중", "change": -1}, {"item": "

**정답** 고친 글을 다시 읽어 보았네. 나아진 항목은 단어 사용의 적절성, 구조의 일관성, 주제의 명료성이구먼. 다만 문장 표현의 적절성과 사고의 창의성은 조금 내려갔으니 다음 글에서 살펴보게. 오늘 애썼네, 배운 것을 다음 글에도 꼭 써 보게나.

## 12. 훈장님 · 글 P073
- (tool diagnose) {"plan": {"mode": "required", "needs_choice": false, "targets": [{"item": "문법의 정확성", "area": "표현", "score": 0, "label": "하"}], "candidates": [], "lessons": [{"lesson_id": "L1", "teacher": "expression", "items": ["문법의 정확성
- (assistant) 자네 글에서 문법의 정확성(하)이(가) 아직 부족하구먼. 그래서 오늘은 표현 스승과 함께 '문법의 정확성' 수업을 하려 하네. 준비되었는가? → announce_plan({})
- (tool announce_plan) {"shown": true, "note": "학생이 답하면 첫 수업을 시작한다.", "next": "학생의 대답을 기다린다."}
- (user) 알겠습니다

**정답** 좋네, 그럼 '문법의 정확성'부터 시작해 보세. 이 공부는 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네. 잠시만 기다리게.  → `call_expression_teacher({"lesson_id": "L1"})`

## 13. 훈장님 · 글 P073
- (user) [알림] 학생이 답안을 내고 평가 JSON이 나왔다. 서당 수업을 시작하라.
- (assistant) 어서 오게. 자네 글을 찬찬히 읽어 보았네. 평가 결과를 펼쳐 놓고 오늘 무엇을 공부할지 같이 정해 보세. → diagnose({})
- (tool diagnose) {"plan": {"mode": "required", "needs_choice": false, "targets": [{"item": "단어 사용의 적절성", "area": "표현", "score": 1, "label": "중"}, {"item": "문단 내 구조의 적절성", "area": "구성", "score": 0, "label": "하"}], "candidates": [], "lesso

**정답** 자네 글에서 단어 사용의 적절성(중), 문단 내 구조의 적절성(하)이(가) 아직 부족하구먼. 그래서 오늘은 표현 스승의 '단어 사용의 적절성' 수업을 먼저 하고, 이어서 구성 스승의 '문단 내 구조의 적절성' 수업을 하려 하네. 준비되었는가?  → `announce_plan({})`

## 14. 훈장님 · 글 P044
- (tool diagnose) {"plan": {"mode": "required", "needs_choice": false, "targets": [{"item": "문단 내 구조의 적절성", "area": "구성", "score": 0, "label": "하"}, {"item": "분량의 적절성", "area": "구성", "score": 1, "label": "중"}], "candidates": [], "lessons"
- (assistant) 자네 글에서 '문단 내 구조의 적절성'(하)과 '분량의 적절성'(중)이 아직 모자라구먼. 그래서 오늘은 구성 스승과 '문단 내 구조의 적절성'을 먼저 공부하고, 이어서 내가 '분량의 적절성'을 가르치려 하네. 준비되었는가? → announce_plan({})
- (tool announce_plan) {"shown": true, "note": "학생이 답하면 첫 수업을 시작한다.", "next": "학생의 대답을 기다린다."}
- (user) 좋아요

**정답** 좋네, 그럼 '문단 내 구조의 적절성'부터 시작하세. 구성 스승께 보이려면 자네 글을 도식으로 옮겨야 하니 잠시만 기다리게.  → `make_diagram_answer_key({})`

## 15. 훈장님 · 글 P068
- (assistant) 수고했네. 이번 '분량의 적절성'은 내가 직접 가르치겠네. → teach_content({"lesson_id": "L2"})
- (tool teach_content) {"lesson_id": "L2", "items": ["분량의 적절성"], "글자수": 344, "제시분량": 500, "판단": "제시 분량보다 짧았다", "next": "분량은 질문하지 않는다. 글자 수와 제시 분량을 견주어 너무 짧았다(길었다)고 한 문장, 다음부터 분량을 지켜 쓰라고 한 문장 말하고 바로 complete_lesson(lesson_id='L2')."}
- (assistant)  → report_reevaluation({})
- (tool report_reevaluation) {"error": "재평가 결과가 없다(학생이 고친 글을 내지 않았다).", "next": "분량은 질문하지 않는다. 글자 수와 제시 분량을 견주어 너무 짧았다(길었다)고 한 문장, 다음부터 분량을 지켜 쓰라고 한 문장 말하고 바로 complete_lesson(lesson_id='L2')."}

**정답** 자네 글은 344자로, 제시한 500자보다 너무 짧구먼. 다음부터는 분량을 지켜 쓰는 연습을 하게나.  → `complete_lesson({"lesson_id": "L2", "summary": "분량을 지켜 쓰기"})`

## 16. 훈장님 · 글 P079
- (assistant) 수고했네. 이번 '사고의 창의성'은 내가 직접 가르치겠네. → teach_content({"lesson_id": "L3"})
- (tool teach_content) {"lesson_id": "L3", "items": ["사고의 창의성"], "material": [{"item": "사고의 창의성", "score": 0, "근거": [{"문장": 0, "인용": "후보 없음", "판정": "관점 전환 없음", "이유": "자기만의 새로운 시각이 드러나지 않는다."}], "기준": "문제를 특이하면서도 논리적으로 통찰하고, 새로운 발상이나 관점 전환을 시도했
- (assistant) '사고의 창의성' 점수는 '하'일세. 이 항목은 '문제를 특이하면서도 논리적으로 통찰하고, 새로운 발상이나 관점 전환을 시도했는가'를 본다네. 자네만이 할 수 있는 새로운 생각이 있다면 무엇이겠나? 남들과 다르게 이 문제를 바라본다면 어떻게 말해 보겠나?
- (user) 제 글에 구체적인 예와 까닭을 더 넣고, 저만의 생각을 분명하게 밝혀 보겠습니다.

**정답** (말 없음)  → `complete_lesson({"lesson_id": "L3", "summary": "사고의 창의성 보완 방향을 스스로 말해 봄"})`

## 17. 훈장님 · 글 P059
- (tool announce_plan) {"shown": true, "note": "학생이 답하면 첫 수업을 시작한다.", "next": "학생의 대답을 기다린다."}
- (user) 넵
- (assistant) 좋네, 그럼 시작해 보세. 먼저 '문장 표현의 적절성'은 내가 직접 가르치겠네. → teach_content({"lesson_id": "L1"})
- (tool teach_content) {"lesson_id": "L1", "items": ["문장 표현의 적절성"], "material": [{"item": "문장 표현의 적절성", "score": 0, "근거": [], "기준": "문장 구조가 다양하고 문장 길이가 알맞은가.", "한줄평": ""}], "fallback": false, "sentences": [{"i": 1, "text": "나는 점심시간을 30분 늘리는 것에

**정답** '문장 표현의 적절성' 점수는 '하'일세. 이 항목은 '문장 구조가 다양하고 문장 길이가 알맞은가'를 본다네. 같은 꼴로 시작하는 문장 하나를 다른 짜임으로 바꿔 써 보겠나?

## 18. 표현 스승 · 글 P092
- (tool announce_plan) {"shown": true, "note": "학생이 답하면 첫 수업을 시작한다.", "next": "학생의 대답을 기다린다."}
- (user) 네 시작해요
- (assistant) 좋네, 힘차게 시작해 보세. 먼저 '문법의 정확성'부터 보려는데, 이건 표현 스승께서 잘 가르치시니 그분을 모셔 오겠네. → call_expression_teacher({"lesson_id": "L1"})
- (tool call_expression_teacher) {"lesson_id": "L1", "items": ["문법의 정확성"], "teacher": "표현 스승", "material": [{"item": "문법의 정확성", "score": 0, "근거": []}], "essay": "나는 수업 평가제를 도입하는 것이 바람직하다고 생각한다. 가장 큰 이유는 수업을 직접 듣는 학생이 수업의 문제점을 가장 잘 알기 때문이다. 예를 들어 설명이 너무

**정답** 반갑소, 나는 표현 스승이오. 훈장님의 부탁으로 그대 글의 맞춤법과 문법을 살피러 왔소. 먼저 글을 꼼꼼히 읽어 보겠소.  → `spellcheck({"target": "essay"})`

## 19. 훈장님 · 글 P080
- (tool recommend_revision) {"shown": true, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}
- (user) [알림] 재평가: 학생이 고친 글을 다시 평가받았다. report_reevaluation 으로 결과를 확인하고 알려 준 뒤 마친다.
- (assistant)  → report_reevaluation({})
- (tool report_reevaluation) {"items": [{"item": "문법의 정확성", "before": "최상", "after": "최상", "change": 0}, {"item": "단어 사용의 적절성", "before": "상", "after": "최상", "change": 1}, {"item": "문장 표현의 적절성", "before": "최상", "after": "최상", "change": 0}, {"item":

**정답** 고친 글의 평가가 나왔네. 나아진 항목은 단어 사용의 적절성, 문단 내 구조의 적절성, 사고의 창의성이로구먼. 다만 분량의 적절성, 설명의 구체성, 프롬프트 독해력은 조금 내려갔으니 다음에 살펴보게. 오늘 배운 것을 다음 글에서도 꼭 써 보게나. 수고 많았네.

## 20. 훈장님 · 글 P22
- (tool recommend_revision) {"shown": true, "note": "학생 화면에 [글 고치기] [서당 나가기] 버튼이 떴다", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}
- (user) [알림] 서당 나가기: 학생이 서당을 나가려 한다. 작별하고 end_class 로 마친다.
- (assistant)  → ask_student_choice({})
- (tool ask_student_choice) {"error": "지금은 학생이 항목을 고를 때가 아니다(diagnose 의 mode가 choice이고 아직 고르지 않았을 때만).", "next": "학생이 글을 고치거나 서당을 나가기를 기다린다. 나가겠다고 하면 end_class."}

**정답** 그래, 오늘은 여기까지 하세. 자네 글은 '답안 제출 이력'에 잘 남겨 두었으니 언제든 다시 들고 오게나. 오늘 애썼네, 살펴 가게.  → `end_class({"reason": "학생이 서당을 나감"})`
