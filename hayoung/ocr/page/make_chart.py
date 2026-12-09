"""README용 그래프: 후보 모델별 오류율(CER, 공백 제외, 쪽별 중앙값) 막대그래프.
값은 results/report.md "항목별 CER 중앙값" 표(1차 비교, 같은 지시문 p0)에서 옮김.
python make_chart.py → ../docs/cer_by_model.png
"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager

for f in ("Malgun Gothic", "NanumGothic", "Noto Sans CJK KR"):
    if any(f == x.name for x in font_manager.fontManager.ttflist):
        plt.rcParams["font.family"] = f
        break

MODELS = ["A.X 4.0 VL Light\n(4비트, 최종)", "Qwen3-VL-8B\n(4비트)", "VARCO 1.7B OCR\n(bf16)", "EasyOCR"]
SETS = [  # (이름, 색, 값: 모델 순서, None = 시험 안 함)
    ("T2 손글씨 쪽(합성) 50장", "#257de0", [2.7, 6.2, 18.1, 44.1]),
    ("T3' 원고지 실제 사진 12장", "#f47230", [9.2, 17.2, 9.9, 67.1]),
    ("T3 빈 종이 실제 사진 5장", "#00b894", [1.6, 4.8, None, None]),
]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"

fig, ax = plt.subplots(figsize=(9, 4.8), dpi=150)
w, gap = 0.26, 0.02
for i, (name, color, vals) in enumerate(SETS):
    for m, v in enumerate(vals):
        x = m + (i - 1) * (w + gap)
        if v is None:
            ax.text(x, 1.2, "미시험", ha="center", va="bottom", fontsize=8, color=TEXT2, rotation=90)
            continue
        ax.bar(x, v, w, color=color, label=name if m == 0 else None, zorder=2)
        ax.text(x, v + 1, f"{v:g}%", ha="center", va="bottom", fontsize=8, color=TEXT)

ax.set_xticks(range(len(MODELS)), MODELS, fontsize=9, color=TEXT)
ax.set_ylabel("CER (%, 낮을수록 좋음)", fontsize=9, color=TEXT2)
ax.set_ylim(0, 75)
ax.grid(axis="y", color=GRID, zorder=0)
for s in ("top", "right", "left"):
    ax.spines[s].set_visible(False)
ax.spines["bottom"].set_color("#bbbbbb")
ax.tick_params(axis="y", colors=TEXT2, labelsize=8, length=0)
ax.set_title("후보 모델별 글자 오류율(CER) — 쪽별 중앙값, 서버 RTX 4090", fontsize=11, color=TEXT, loc="left")
ax.legend(frameon=False, fontsize=8, loc="upper left")
fig.tight_layout()
out = Path(__file__).resolve().parent.parent / "docs" / "cer_by_model.png"
out.parent.mkdir(exist_ok=True)
fig.savefig(out, facecolor="white")
print(out)
