"""칸 분류기 학습 (4090용, 4060에서도 돌아감).

예) 폰트로 시험:   python train.py --glyphs data/fonts.npz --epochs 3 --steps 300 --out runs/font_smoke
    AI Hub 본 학습: python train.py --glyphs data/aihub.npz data/fonts.npz --holdout-frac 0.02 --epochs 30 --out runs/aihub_v1

- 학습 이미지는 매번 새로 합성(dataset.CellDataset)하므로 epoch = steps × batch 장.
- 모델 고르기는 합성 검증셋(학습에 안 쓴 글자 이미지로 합성)으로만 한다.
  실제 사진 12장(eval_real)은 시험용이라 epoch마다 점수를 찍기만 한다(--real).
- 저장: <out>/last.pt, best.pt (cfg·글자 목록 포함), log.jsonl
"""
from __future__ import annotations

import argparse
import json
import math
import os
import time
from pathlib import Path

import numpy as np
import torch
from torch import nn
from torch.utils.data import DataLoader

from charset import MAIN, SUFFIX
from dataset import CellDataset, load_glyphs
from model import CellNet


def split_glyphs(paths, holdout_frac: float, holdout_src: str | None, seed: int = 0):
    """검증용 글자 이미지 떼어 두기: 특정 source(폰트 하나 등) 또는 글자마다 일정 비율."""
    if holdout_src:
        return load_glyphs(paths, holdout_src, False), load_glyphs(paths, holdout_src, True)
    allg = load_glyphs(paths)
    rng = np.random.default_rng(seed)
    tr, va = {}, {}
    for ch, imgs in allg.items():
        idx = rng.permutation(len(imgs))
        k = int(len(imgs) * holdout_frac) if len(imgs) >= 10 else 0
        va_i, tr_i = idx[:k], idx[k:]
        tr[ch] = [imgs[i] for i in tr_i]
        if k:
            va[ch] = [imgs[i] for i in va_i]
    return tr, va


@torch.no_grad()
def evaluate(model, loader, device) -> dict:
    model.eval()
    n = ok_m = ok_all = ok_blank = 0
    for x, ym, ys in loader:
        x, ym, ys = x.to(device, non_blocking=True), ym.to(device), ys.to(device)
        with torch.autocast("cuda", dtype=torch.bfloat16):
            a, b = model(x)
        pm, ps = a.argmax(1), b.argmax(1)
        n += len(x)
        ok_m += (pm == ym).sum().item()
        ok_all += ((pm == ym) & (ps == ys)).sum().item()
        ok_blank += ((pm == 0) == (ym == 0)).sum().item()
    return dict(val_main=ok_m / n, val_cell=ok_all / n, val_blank=ok_blank / n)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--glyphs", nargs="+", required=True)
    ap.add_argument("--holdout-src", help="이 source를 통째로 검증용으로(예: font:HMKMRHD.TTF)")
    ap.add_argument("--holdout-frac", type=float, default=0.03)
    ap.add_argument("--epochs", type=int, default=20)
    ap.add_argument("--steps", type=int, default=2000, help="epoch당 step 수")
    ap.add_argument("--bs", type=int, default=256)
    ap.add_argument("--lr", type=float, default=2e-3)
    ap.add_argument("--wd", type=float, default=0.05)
    ap.add_argument("--width", type=int, default=64)
    ap.add_argument("--workers", type=int, default=max(1, min(12, (os.cpu_count() or 4) - 2)))
    ap.add_argument("--val-size", type=int, default=20000)
    ap.add_argument("--real", action="store_true", help="epoch마다 실제 사진 12장 점수도 찍기(보고용)")
    ap.add_argument("--resume")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()

    torch.backends.cudnn.benchmark = True
    torch.backends.cuda.matmul.allow_tf32 = True
    torch.backends.cudnn.allow_tf32 = True
    dev = "cuda"
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)

    tr_g, va_g = split_glyphs([Path(p) for p in a.glyphs], a.holdout_frac, a.holdout_src)
    print(f"글자 종류: 학습 {len(tr_g)}, 검증 {len(va_g)} | 이미지 학습 {sum(map(len, tr_g.values()))}, "
          f"검증 {sum(map(len, va_g.values()))}")
    train_ds = CellDataset(tr_g, a.steps * a.bs, seed=1)
    val_ds = CellDataset(va_g, a.val_size, seed=12345)
    kw = dict(num_workers=a.workers, pin_memory=True, persistent_workers=a.workers > 0)
    tl = DataLoader(train_ds, batch_size=a.bs, shuffle=False, drop_last=True, **kw)
    vl = DataLoader(val_ds, batch_size=512, **kw)

    model = CellNet(width=a.width).to(dev).to(memory_format=torch.channels_last)
    opt = torch.optim.AdamW(model.parameters(), lr=a.lr, weight_decay=a.wd)
    total = a.epochs * a.steps
    warm = min(1000, total // 20)
    sched = torch.optim.lr_scheduler.LambdaLR(
        opt, lambda s: (s + 1) / warm if s < warm else 0.5 * (1 + math.cos(math.pi * (s - warm) / max(1, total - warm))))
    ce = nn.CrossEntropyLoss(label_smoothing=0.1)
    start, best = 0, -1.0
    if a.resume:
        ck = torch.load(a.resume, map_location=dev, weights_only=False)
        model.load_state_dict(ck["model"]); opt.load_state_dict(ck["opt"]); sched.load_state_dict(ck["sched"])
        start, best = ck["epoch"] + 1, ck.get("best", -1.0)

    real = None
    if a.real:
        from eval_real import predict, real_cells, report
        real = real_cells()
        print(f"실제 칸 {len(real)}개 (보고용)")

    cfg = dict(width=a.width, main=MAIN, suffix=SUFFIX, glyphs=a.glyphs, input="cellocr.cell_view 64x64")
    log = open(out / "log.jsonl", "a", encoding="utf-8")
    for ep in range(start, a.epochs):
        train_ds.seed = 1 + ep  # epoch마다 다른 합성(작업자 재시작 없이도 persistent면 이어짐)
        model.train()
        t0, run, k = time.time(), 0.0, 0
        for x, ym, ys in tl:
            x = x.to(dev, non_blocking=True).to(memory_format=torch.channels_last)
            ym, ys = ym.to(dev, non_blocking=True), ys.to(dev, non_blocking=True)
            with torch.autocast("cuda", dtype=torch.bfloat16):
                pa, pb = model(x)
                loss = ce(pa.float(), ym) + 0.5 * ce(pb.float(), ys)
            opt.zero_grad(set_to_none=True)
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 2.0)
            opt.step(); sched.step()
            run += loss.item(); k += 1
            if k % 200 == 0:
                print(f"  ep{ep} step {k}/{a.steps} loss {run / k:.3f} {k * a.bs / (time.time() - t0):.0f} img/s", flush=True)
        rec = dict(epoch=ep, loss=run / max(1, k), sec=round(time.time() - t0), lr=sched.get_last_lr()[0])
        rec.update(evaluate(model, vl, dev))
        if real is not None:
            r = report(real, predict(model, [c[4] for c in real], dev), verbose=True)
            rec.update({f"real_{kk}": v for kk, v in r.items()})
        print(json.dumps(rec, ensure_ascii=False), flush=True)
        log.write(json.dumps(rec, ensure_ascii=False) + "\n"); log.flush()
        ck = dict(model=model.state_dict(), opt=opt.state_dict(), sched=sched.state_dict(), epoch=ep, cfg=cfg, best=best)
        if rec["val_cell"] > best:
            best = ck["best"] = rec["val_cell"]
            torch.save(ck, out / "best.pt")
        torch.save(ck, out / "last.pt")
    print("끝. best val_cell", best)


if __name__ == "__main__":
    main()
