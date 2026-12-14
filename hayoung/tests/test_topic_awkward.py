"""U9: 문제생성이 낸 어색한 논제를 검수에서 거른다(거르면 _fill이 다시 뽑는다).
12-14 앱 QA F09: "학교가 가정에서 버려지는 전등을 끄는 캠페인처럼 전기 절약을 강제해도 되는가?"
— '처럼'이 붙은 말 앞에 목적어가 있는 관형절이 또 붙어(전등을 끄는 캠페인처럼) 비유가 겹치고 문장이 꼬인다."""
import csv, json
from pathlib import Path

import pytest

import topic_filters as tf

QG = Path(__file__).resolve().parent.parent / "question_gen"

BAD = [
    "학교가 가정에서 버려지는 전등을 끄는 캠페인처럼 전기 절약을 강제해도 되는가?",
    "정부가 쓰레기를 줄이는 운동처럼 일회용 컵 사용을 막아야 하는가?",
    "학생이 휴대폰을 끄는 시간처럼 게임 시간을 정해야 하는가?",
]
GOOD = [  # 학습 데이터에 있는 '처럼·같이·만큼' 논제(사람이 고른 것)
    "일본 제품 불매운동처럼 국가 간 갈등으로 물건을 사지 않는 것은 정당한가?",
    "청소년이 쉽게 사는 액상 전자담배를 담배처럼 규제해야 하는가?",
    "사람처럼 생긴 로봇이 사람 일자리를 대신하는 것은 바람직한가?",
    "방송이 실제처럼 꾸민 연출을 밝히지 않는 것은 시청자를 속이는 것인가?",
    "학교는 군대처럼 엄격한 규칙을 두어야 하는가?",
    "AI가 사람처럼 창작할 수 있는가?",
]


@pytest.mark.parametrize("q", BAD)
def test_awkward_rejected(q):
    assert tf.awkward_issue(q) == "비유 겹침(관형절+처럼)"


@pytest.mark.parametrize("q", GOOD)
def test_good_kept(q):
    assert tf.awkward_issue(q) is None


def _training_questions():
    with open(QG / "data" / "학습용_논제_통합_1100.csv", encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            for k in ("논제1", "논제2"):
                if (row.get(k) or "").strip():
                    yield row[k].strip()


def test_training_data_not_dropped():
    """사람이 고른 학습용 논제(2천여 개)는 하나도 떨어뜨리지 않는다."""
    qs = list(_training_questions())
    assert len(qs) > 1000
    assert [q for q in qs if tf.awkward_issue(q)] == []


def test_service_demo_not_dropped():
    """서비스 시연에서 낸 논제도 떨어뜨리지 않는다."""
    qs = []
    for p in (QG / "runs" / "ax_qg_v1").glob("service_demo_adapter*.jsonl"):
        for line in p.read_text(encoding="utf8").splitlines():
            qs += [t["question"] for t in json.loads(line).get("response", {}).get("topics", [])]
    assert qs
    assert [q for q in qs if tf.awkward_issue(q)] == []


def test_verify_uses_awkward_rule():
    """검수(QGService.verify)가 코드 검사에서 이 규칙을 쓴다 → 탈락하면 _fill이 다시 뽑는다."""
    src = (QG / "ft" / "qg_service.py").read_text(encoding="utf8")
    assert "tf.awkward_issue(q)" in src
