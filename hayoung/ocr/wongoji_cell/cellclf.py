"""학습한 칸 분류기를 파이프라인 인식기로 쓰기 (4060 추론).

pipeline.py는 인식기에 `read(img, row, c) -> (글자, 신뢰도, 후보)`를 부른다.
분류기는 빈칸도 직접 판별한다(handles_blank=True) → 잉크 문턱을 쓰지 않는다.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent / "train"))
from charset import MAIN, SUFFIX, join_label  # noqa: E402
from dataset import to_tensor  # noqa: E402
from model import CellNet  # noqa: E402

from cellocr import cell_view  # noqa: E402


class CellClassifier:
    name = "cellnet"
    handles_blank = True

    def __init__(self, ckpt: str | Path, device: str | None = None, topk: int = 3):
        self.device = device or ("cuda" if torch.cuda.is_available() else "cpu")
        ck = torch.load(ckpt, map_location=self.device, weights_only=False)
        cfg = ck["cfg"]
        assert cfg["main"] == MAIN and cfg["suffix"] == SUFFIX, "글자 목록이 학습 때와 다름"
        self.model = CellNet(width=cfg["width"]).to(self.device).eval()
        self.model.load_state_dict(ck["model"])
        self.version = f"{Path(ckpt).parent.name}/ep{ck['epoch']}"
        self.topk = topk

    @torch.no_grad()
    def read_views(self, views: list[np.ndarray]) -> list[tuple[str, float, list[str]]]:
        x = torch.stack([to_tensor(v) for v in views]).to(self.device)
        a, b = self.model(x)
        pa, pb = a.softmax(1), b.softmax(1)
        ta, ia = pa.topk(self.topk, 1)
        cb, ib = pb.max(1)
        out = []
        for k in range(len(views)):
            best = join_label(int(ia[k, 0]), int(ib[k]))
            alts = [join_label(int(i), 0) for i in ia[k, 1:]]
            out.append((best, float(ta[k, 0] * cb[k]), [s for s in alts if s]))
        return out

    def read(self, img, row, c):
        return self.read_views([cell_view(img, row, c)])[0]
