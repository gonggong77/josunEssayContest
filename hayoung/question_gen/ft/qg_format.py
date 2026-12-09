"""문제생성 LLM(논제 추천 모델) 입력·출력 템플릿 — 학습과 서비스가 같이 쓴다.

입력(모델 채팅 템플릿의 user 칸):
    카테고리: {카테고리}
    키워드: {키워드}                 (비면 "키워드 없음")
    기사 제목: {기사 제목}           (기사 행만)
    기사 요약: {기사 요약}           (기사 행만)
    중고등학생이 찬반 근거를 댈 수 있는 논제 2개를 만들어 주세요.
출력(assistant 칸):
    1. 논제1
    2. 논제2
system 칸은 쓰지 않는다(A.X 4.0 Light 템플릿은 기본 system 문구를 붙이지 않음).
"""
import re

TAIL = "중고등학생이 찬반 근거를 댈 수 있는 논제 2개를 만들어 주세요."
NO_KW = "키워드 없음"


def build_user(category, keyword="", title="", summary=""):
    lines = [f"카테고리: {category.strip()}", f"키워드: {(keyword or '').strip() or NO_KW}"]
    if (title or "").strip():
        lines += [f"기사 제목: {title.strip()}", f"기사 요약: {(summary or '').strip()}"]
    lines.append(TAIL)
    return "\n".join(lines)


def build_answer(q1, q2):
    return f"1. {q1.strip()}\n2. {q2.strip()}"


def messages(category, keyword="", title="", summary=""):
    return [{"role": "user", "content": build_user(category, keyword, title, summary)}]


def parse_answer(text):
    """'1. …\\n2. …' → [논제1, 논제2] (번호 줄만, 최대 2개)."""
    out = []
    for line in (text or "").splitlines():
        m = re.match(r"\s*\d+\s*[.)]\s*(.+?)\s*$", line)
        if m:
            out.append(m.group(1))
    return out[:2]
