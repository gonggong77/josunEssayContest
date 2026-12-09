"""학습·검증 손실 그래프: runs/ax_qg_v1/loss_log.jsonl → runs/ax_qg_v1/loss_curve.png

사용:
    python ft/plot_loss.py                       # 기본 경로
    python ft/plot_loss.py --run runs/ax_qg_v1 --best 60

loss_log.jsonl 마지막의 step 186 eval_loss(1.5054)는 학습이 끝난 뒤 최저 체크포인트(step 60)를
다시 잰 값이라 곡선에서 뺀다(같은 step의 첫 eval_loss만 씀).
"""
import argparse, json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from matplotlib import font_manager  # noqa: E402

BLUE, ORANGE = "#257de0", "#f47230"          # 학습, 검증
TEXT, MUTED, GRID = "#191919", "#666666", "#e6e6e6"


def korean_font():
    names = {f.name for f in font_manager.fontManager.ttflist}
    for n in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR", "AppleGothic"):
        if n in names:
            return n
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", default=str(Path(__file__).resolve().parent.parent / "runs" / "ax_qg_v1"))
    ap.add_argument("--best", type=int, default=60)
    a = ap.parse_args()
    run = Path(a.run)
    rows = [json.loads(l) for l in open(run / "loss_log.jsonl", encoding="utf-8") if l.strip()]
    train = [(r["step"], r["loss"]) for r in rows if "loss" in r]
    val, seen = [], set()
    for r in rows:
        if "eval_loss" in r and r["step"] not in seen:
            seen.add(r["step"]); val.append((r["step"], r["eval_loss"]))
    best = dict(val)[a.best]

    f = korean_font()
    if f:
        plt.rcParams["font.family"] = f
    plt.rcParams["axes.unicode_minus"] = False
    fig, ax = plt.subplots(figsize=(8, 4.5), dpi=150)
    ax.plot(*zip(*train), color=BLUE, lw=2, label="학습 손실")
    ax.plot(*zip(*val), color=ORANGE, lw=2, marker="o", ms=5, label="검증 손실")
    ax.axvline(a.best, color=MUTED, lw=1, ls="--")
    ax.plot([a.best], [best], marker="o", ms=9, color=ORANGE, markeredgecolor="white", markeredgewidth=2, zorder=5)
    ax.annotate(f"step {a.best} 선택 (검증 {best:.3f})", (a.best, best), xytext=(a.best + 8, best + 0.9),
                color=TEXT, fontsize=10, arrowprops=dict(arrowstyle="-", color=MUTED, lw=1))
    ax.set_xlabel("step (3에폭 = 186)", color=MUTED)
    ax.set_ylabel("손실", color=MUTED)
    ax.set_title("QLoRA 학습·검증 손실 (A.X 4.0 Light, 학습 990 / 검증 110)", color=TEXT, fontsize=12, loc="left")
    ax.grid(axis="y", color=GRID, lw=1)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color(GRID)
    ax.tick_params(colors=MUTED)
    ax.legend(frameon=False, labelcolor=TEXT)
    fig.tight_layout()
    out = run / "loss_curve.png"
    fig.savefig(out)
    print(out, f"train {len(train)}점, val {len(val)}점, step {a.best} 검증 {best:.4f}")


if __name__ == "__main__":
    main()
