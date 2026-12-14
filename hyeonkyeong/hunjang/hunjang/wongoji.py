"""원고지 글자 수: 일반 원고지 규칙대로 20칸 원고지에 놓았을 때 마지막 글자가 놓인 칸 번호.

앱 app/src/components/Wongoji.tsx 의 layout()·wongojiCount()와 같은 규칙이다(학생이 원고지 화면에서 보는 숫자와 같아야 한다).
  - 문단 첫 칸은 들여쓰기로 비운다(분량에 든다).
  - 띄어쓰기도 한 칸이다. 다만 줄 첫 칸에 오는 띄어쓰기는 칸을 쓰지 않는다.
  - 문단이 끝나면(줄바꿈) 줄바꿈 자리 한 칸을 쓰고 그 줄 남은 칸을 비운다. 문단이 줄 끝 칸까지 꽉 찼으면 빈 줄 없이 다음 줄에서 시작한다.
  - 글 끝의 빈칸·빈 줄은 세지 않는다.
eval_llm/direct545/평가JSON.py 에 같은 함수가 있다(따로 도는 프로세스라 복사해 둠). 바꾸면 셋 다 바꾼다.
"""
COLS = 20


def wongoji_count(text, cols=COLS):
    n = last = 0
    paras = (text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    for pi, p in enumerate(paras):
        n += 1  # 들여쓰기
        for ch in p:
            if ch == " " and n % cols == 0:
                continue
            n += 1
            if ch.strip():
                last = n
        if pi < len(paras) - 1:
            if n % cols:  # 줄을 꽉 채운 문단이면 줄바꿈 칸·빈 줄 없이 바로 다음 줄에서 시작한다
                n += 1  # 줄바꿈 자리
                n += -n % cols
    return last
