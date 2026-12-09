"""칸 분류기: 64×64 흑백 → (주 글자, 붙은 부호). 작은 ResNet, 약 3M 매개변수."""
from __future__ import annotations

import torch
from torch import nn

from charset import MAIN, SUFFIX


def block(cin: int, cout: int, stride: int) -> nn.Module:
    return Res(cin, cout, stride)


class Res(nn.Module):
    def __init__(self, cin: int, cout: int, stride: int):
        super().__init__()
        self.f = nn.Sequential(
            nn.Conv2d(cin, cout, 3, stride, 1, bias=False), nn.BatchNorm2d(cout), nn.ReLU(inplace=True),
            nn.Conv2d(cout, cout, 3, 1, 1, bias=False), nn.BatchNorm2d(cout))
        self.skip = nn.Identity() if stride == 1 and cin == cout else nn.Sequential(
            nn.Conv2d(cin, cout, 1, stride, bias=False), nn.BatchNorm2d(cout))
        self.act = nn.ReLU(inplace=True)

    def forward(self, x):
        return self.act(self.f(x) + self.skip(x))


class CellNet(nn.Module):
    def __init__(self, width: int = 64, n_main: int = len(MAIN), n_suffix: int = len(SUFFIX)):
        super().__init__()
        w = width
        self.stem = nn.Sequential(nn.Conv2d(1, w // 2, 3, 1, 1, bias=False), nn.BatchNorm2d(w // 2), nn.ReLU(inplace=True))
        self.body = nn.Sequential(
            block(w // 2, w, 1), block(w, w, 1),          # 64
            block(w, w * 2, 2), block(w * 2, w * 2, 1),   # 32
            block(w * 2, w * 4, 2), block(w * 4, w * 4, 1),  # 16
            block(w * 4, w * 4, 2),                       # 8
        )
        self.pool = nn.AdaptiveAvgPool2d(1)
        self.drop = nn.Dropout(0.2)
        self.main = nn.Linear(w * 4, n_main)
        self.suffix = nn.Linear(w * 4, n_suffix)

    def forward(self, x):
        h = self.drop(self.pool(self.body(self.stem(x))).flatten(1))
        return self.main(h), self.suffix(h)


if __name__ == "__main__":
    m = CellNet()
    print(sum(p.numel() for p in m.parameters()) / 1e6, "M params")
    a, b = m(torch.zeros(2, 1, 64, 64))
    print(a.shape, b.shape)
