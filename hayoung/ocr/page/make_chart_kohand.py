"""README용 그래프: 서비스 OCR KoHandOCR vs 이전 A.X 4.0 VL Light(4비트) — 오류율·고쳐 버림·한 장당 시간.
값은 README "최종 결론" 표와 같음(KoHandOCR: hayoung/server/README.md 채점, A.X: results/report.md·../results/compare2.md).
스타일은 make_chart.py(cer_by_model.png)와 같게 맞춤. 단위가 달라 축을 하나로 합치지 않고 세 칸으로 나눔.
python make_chart_kohand.py → ../docs/kohand_vs_axvl.png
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

MODELS = ["KoHandOCR\n(서비스)", "A.X 4.0 VL Light\n(4비트, 이전)"]
COLORS = ["#257de0", "#f47230"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
PANELS = [  # (제목, 막대 높이, 막대 위 글, y 상한)
    ("글자 오류율 CER (%, 공백 제외)", [1.4, 1.5], ["1.4%", "1.5%"], 2.0),
    ("틀린 맞춤법 20곳 중 고쳐 버림 (곳)", [2, 10], ["2곳", "10곳"], 12),
    ("한 장당 시간 (초)", [0.41, 1.79], ["0.34~0.41초", "1.79초"], 2.2),   # KoHandOCR은 범위의 큰 값까지 그림
]

fig, axes = plt.subplots(1, 3, figsize=(9, 3.6), dpi=150)
for ax, (title, vals, labels, top) in zip(axes, PANELS):
    for m, (v, lab) in enumerate(zip(vals, labels)):
        ax.bar(m, v, 0.55, color=COLORS[m], zorder=2)
        ax.text(m, v + top * 0.02, lab, ha="center", va="bottom", fontsize=8, color=TEXT)
    ax.set_xticks(range(len(MODELS)), MODELS, fontsize=8, color=TEXT)
    ax.set_xlim(-0.6, 1.6)
    ax.set_ylim(0, top)
    ax.set_title(title, fontsize=9, color=TEXT, loc="left")
    ax.grid(axis="y", color=GRID, zorder=0)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#bbbbbb")
    ax.tick_params(axis="y", colors=TEXT2, labelsize=8, length=0)
fig.suptitle("서비스 OCR KoHandOCR vs 이전 A.X VL — T3 손글씨 사진 5장, 낮을수록 좋음", fontsize=11, color=TEXT, x=0.01, ha="left")
fig.text(0.01, 0.01, "KoHandOCR 시간 막대는 범위(0.34~0.41초)의 큰 값까지 그림.", fontsize=7, color=TEXT2)
fig.tight_layout(rect=(0, 0.04, 1, 1))
out = Path(__file__).resolve().parent.parent / "docs" / "kohand_vs_axvl.png"
out.parent.mkdir(exist_ok=True)
fig.savefig(out, facecolor="white")
print(out)
