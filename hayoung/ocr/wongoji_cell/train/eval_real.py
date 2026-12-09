"""검수한 실제 사진 12장의 칸으로 분류기를 평가한다(시험용: 학습·모델 선택에 쓰지 않는다).

사용: python eval_real.py <체크포인트.pt> [사진 폴더]
"""
from __future__ import annotations

import sys
import unicodedata
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cellocr import cell_view  # noqa: E402
from gridfind import find_grid  # noqa: E402
from labels import LABEL_DIR, load  # noqa: E402

from charset import join_label  # noqa: E402
from dataset import to_tensor  # noqa: E402

PHOTOS = Path.home() / "Desktop" / "원고지손글씨"  # 기본 <원고지 사진 폴더>, 다른 곳이면 두 번째 인자로 줌
SKIP_ROWS = {"20261207_112436.png": range(5, 10)}  # 칸 찾기가 밀린 줄


def real_cells(photos: Path = PHOTOS):
    """[(사진, 줄, 칸, 정답 문자열, 64×64 입력)] — `?`(못 읽음·글자 아님) 칸은 뺀다."""
    out = []
    for lp in sorted(LABEL_DIR.glob("*.json")):
        lab = load(lp)
        if lab.get("status") != "reviewed":
            continue
        grid, img = find_grid(photos / lab["image"])
        skip = SKIP_ROWS.get(lab["image"], ())
        lq = {tuple(x) for x in lab.get("literal_q", [])}
        for r, (row, lrow) in enumerate(zip(grid.rows, lab["cells"])):
            if r in skip:
                continue
            for c, t in enumerate(lrow):
                if t == "?" and (r, c) not in lq:
                    continue
                out.append((lab["image"], r, c, t, cell_view(img, row, c)))
    return out


def kind(t: str) -> str:
    if not t:
        return "빈칸"
    if all("가" <= ch <= "힣" for ch in t):
        return "한글"
    if all(ch.isdigit() for ch in t):
        return "숫자"
    if all(unicodedata.category(ch).startswith("P") for ch in t):
        return "문장부호"
    return "섞임"


@torch.no_grad()
def predict(model, views: list[np.ndarray], device: str = "cuda", bs: int = 512):
    model.eval()
    out = []
    for i in range(0, len(views), bs):
        x = torch.stack([to_tensor(v) for v in views[i:i + bs]]).to(device)
        a, b = model(x)
        pa, pb = a.softmax(1), b.softmax(1)
        ca, ia = pa.max(1)
        cb, ib = pb.max(1)
        for k in range(len(x)):
            out.append((join_label(int(ia[k]), int(ib[k])), float(ca[k] * cb[k])))
    return out


def report(cells, preds, verbose: bool = True) -> dict:
    truth_fill = np.array([bool(c[3]) for c in cells])
    pred_fill = np.array([bool(p[0]) for p in preds])
    blank_acc = float((truth_fill == pred_fill).mean())
    by = defaultdict(lambda: [0, 0])
    conf = Counter()
    for c, (p, _) in zip(cells, preds):
        t = c[3]
        if not t:
            continue
        by[kind(t)][0] += p == t
        by[kind(t)][1] += 1
        if p != t:
            conf[(t, p)] += 1
    ok = sum(v[0] for v in by.values()); n = sum(v[1] for v in by.values())
    res = dict(blank_acc=blank_acc, char_acc=ok / max(1, n),
               miss=int((truth_fill & ~pred_fill).sum()), false=int((~truth_fill & pred_fill).sum()))
    if verbose:
        print(f"[실제 칸 {len(cells)}] 빈칸 판별 {blank_acc:.1%} (놓침 {res['miss']}, 오인 {res['false']}) | "
              f"글자 {ok}/{n} = {ok / max(1, n):.1%}")
        print("   " + ", ".join(f"{k} {o}/{m}={o / m:.0%}" for k, (o, m) in sorted(by.items(), key=lambda kv: -kv[1][1])))
        print("   자주 틀림:", ", ".join(f"{t}→{p or '∅'}×{k}" for (t, p), k in conf.most_common(15)))
    return res


if __name__ == "__main__":
    from model import CellNet
    ck = torch.load(sys.argv[1], map_location="cuda", weights_only=False)
    m = CellNet(width=ck["cfg"]["width"]).cuda()
    m.load_state_dict(ck["model"])
    cells = real_cells(Path(sys.argv[2]) if len(sys.argv) > 2 else PHOTOS)
    report(cells, predict(m, [c[4] for c in cells]))
