"""direct545 공용: 항목 정의, 545 파일 읽기, 정답(교사 3명 중앙값), 본문 만들기."""
import json
import statistics
from pathlib import Path

# 앱 서빙용 복사본(josunEssayContest/eval_llm/direct545). 학습·데이터 코드의 원본은 C:/josunContest/direct545 에 있다.
# 여기서 ROOT는 이 저장소 루트(tools/, .env)다. 학습용 545 원본(data_clean)은 이 저장소에 없다.
ROOT = Path(__file__).resolve().parent.parent.parent    # 저장소 루트(josunEssayContest)
HERE = Path(__file__).resolve().parent
DATA = HERE / "data"


def load_params(path=None):
    """params.yaml(이 폴더) 읽기. 설정값은 코드가 아니라 이 파일에 둔다."""
    import yaml
    return yaml.safe_load(Path(path or HERE / "params.yaml").read_text(encoding="utf-8"))


P = load_params()
SEED = P["데이터"]["시드"]

# (코드, 이름, 대분류 키, 칸 번호) — 칸 순서는 메모리 reference-545-score-array-order / metrics_v4.MAP 과 같다.
ITEMS = [
    ("org_essay", "글 구조의 완결성", "org", 0),
    ("org_paragraph", "문단 내 구조의 적절성", "org", 1),
    ("org_coherence", "구조의 일관성", "org", 2),
    ("con_clearance", "주제의 명료성", "cont", 0),
    ("con_novelty", "사고의 창의성", "cont", 1),
    ("con_prompt", "프롬프트 독해력", "cont", 2),
    ("con_description", "설명의 구체성", "cont", 3),
    ("exp_grammar", "문법의 정확성", "exp", 0),
    ("exp_vocab", "단어 사용의 적절성", "exp", 1),
    ("exp_style", "문장 표현의 적절성", "exp", 2),
]
CODES = [c for c, *_ in ITEMS]
NAME = {c: n for c, n, *_ in ITEMS}
WKEY = {"org": "organization_weight", "cont": "content_weight", "exp": "expression_weight"}
DETAIL = {"org": "essay_scoreT_org", "cont": "essay_scoreT_cont", "exp": "essay_scoreT_exp"}
MARK = "#@문장구분#"


def label_files():
    return sorted((ROOT / "data_clean/545").glob("*/라벨링데이터_261117/*/*/*.json"))


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def raters(d):
    """{코드: [교사1, 교사2, 교사3]} — 가중치 0(미평가) 항목은 뺀다."""
    det = d["score"]["essay_scoreT_detail"]
    out = {}
    for code, _, grp, k in ITEMS:
        if not d["rubric"][WKEY[grp]].get(code):
            continue
        out[code] = [int(r[k]) for r in det[DETAIL[grp]]]
    return out


def median_label(rs):
    return {c: int(statistics.median(v)) for c, v in rs.items()}


def essay_text(d):
    return "\n".join(p["paragraph_txt"] for p in d["paragraph"]).replace(MARK, "")


def load_jsonl(p):
    return [json.loads(l) for l in open(p, encoding="utf-8") if l.strip()]
