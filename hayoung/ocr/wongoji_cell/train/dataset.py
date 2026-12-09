"""학습 데이터: 글자 묶음(.npz)에서 글자를 뽑아 synth로 칸 이미지를 매번 새로 합성한다.

뽑는 비율(기본): 빈칸 18%, 부호만 8%, 숫자 한 자·두 자 5%, 글자+붙은 부호 5%, 나머지 한글.
실제 답안의 빈칸 비율(약 50%)보다 낮게 둔다: 빈칸은 쉽게 배우고 한글 2,350자에 학습을 더 쓴다.
"""
from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path

import numpy as np
import torch
from torch.utils.data import Dataset

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cellocr import normalize_paper  # noqa: E402

from charset import DIGIT_PAIRS, DIGITS, HANGUL, MAIN_ID, PUNCT, SUFFIX, SUFFIX_ID  # noqa: E402
from synth import Synth  # noqa: E402

MIX = dict(blank=0.18, punct=0.08, digit=0.05, suffix=0.05)
SUFFIX_W = {".": 0.55, ",": 0.15, '."': 0.15, '"': 0.05, "'": 0.03, ".'": 0.03, "?": 0.02, "!": 0.02}


def load_glyphs(paths: list[Path], holdout: str | None = None, keep_holdout: bool = False):
    """여러 묶음을 {글자: [이미지]}로 합친다. holdout: 이 source(예: 'font:HMKMRHD.TTF')만 검증용으로 뺌."""
    glyphs = defaultdict(list)
    for p in paths:
        d = np.load(p)
        for img, lab, src in zip(d["images"], d["labels"], d["source"]):
            if holdout is not None and ((str(src) == holdout) != keep_holdout):
                continue
            glyphs[str(lab)].append(img)
    return dict(glyphs)


class CellDataset(Dataset):
    def __init__(self, glyphs: dict, length: int, seed: int = 0, mix: dict = MIX):
        self.glyphs = glyphs
        self.length = length
        self.seed = seed
        self.mix = mix
        self.hangul = [c for c in HANGUL if c in glyphs]
        self.digits = [c for c in DIGITS if c in glyphs]
        self.synth = None

    def __len__(self):
        return self.length

    def _init(self, idx):
        # 작업자(worker)마다 다른 난수
        info = torch.utils.data.get_worker_info()
        wid = info.id if info else 0
        self.synth = Synth(self.glyphs, seed=self.seed * 1000 + wid)
        self.rng = np.random.default_rng(self.seed * 7919 + wid)

    def sample_label(self) -> tuple[str, str]:
        r = self.rng.random()
        m = self.mix
        if r < m["blank"]:
            return "", ""
        r -= m["blank"]
        if r < m["punct"]:
            return str(self.rng.choice(PUNCT, p=[0.45, 0.3, 0.07, 0.04, 0.06, 0.08])), ""
        r -= m["punct"]
        if r < m["digit"] and self.digits:
            return (str(self.rng.choice(DIGIT_PAIRS)) if self.rng.random() < 0.6 else str(self.rng.choice(self.digits))), ""
        r -= m["digit"]
        ch = self.hangul[self.rng.integers(len(self.hangul))]
        if r < m["suffix"]:
            keys = list(SUFFIX_W)
            return ch, str(self.rng.choice(keys, p=np.array(list(SUFFIX_W.values())) / sum(SUFFIX_W.values())))
        return ch, ""

    def __getitem__(self, idx):
        if self.synth is None:
            self._init(idx)
        main, suf = self.sample_label()
        img = normalize_paper(self.synth.render(main, suf))
        x = torch.from_numpy(img).float().div_(255).sub_(0.5).div_(0.5).unsqueeze(0)
        mid = MAIN_ID["<blank>"] if main == "" else MAIN_ID[main]
        return x, mid, SUFFIX_ID[suf]


def to_tensor(img: np.ndarray) -> torch.Tensor:
    """추론용: cell_view 결과(uint8 64×64) → (1, 64, 64)."""
    return torch.from_numpy(img).float().div(255).sub(0.5).div(0.5).unsqueeze(0)


assert set(SUFFIX_W) <= set(SUFFIX)
