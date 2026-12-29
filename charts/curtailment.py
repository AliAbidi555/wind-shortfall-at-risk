"""Chart: worst-5% wind shortfall as a share of capacity, with and without curtailment."""
import sys
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
sys.path.insert(0, str(Path(__file__).parents[1]/"backtest"))
from curtailment import join

INK, SOFT, GRID, AXIS, BLUE, ORANGE = "#191919", "#666666", "#e7e7e7", "#c2c2c2", "#257de0", "#f47230"

def main(archive, folder, out):
    d, _ = join(archive, folder)
    d = d[d.cut.notna()]
    miss = 100*(d.OPT-d.ACTUAL)/d.MCR
    pub = miss.groupby(d.year).quantile(.95)
    adj = (miss-100*d.cut/d.MCR).groupby(d.year).quantile(.95)
    plt.rcParams["font.family"] = ["Inter", "DejaVu Sans"]
    fig, ax = plt.subplots(figsize=(8, 6.7), dpi=200)
    fig.subplots_adjust(left=.075, right=.76, top=.74, bottom=.2)
    ax.fill_between(pub.index, adj, pub, color=ORANGE, alpha=.12, lw=0)
    for s, c, z in ((pub, ORANGE, 3), (adj, BLUE, 4)):
        ax.plot(s.index, s, color=c, lw=2.2, marker="o", ms=9, mec="white", mew=2, zorder=z, clip_on=False)
    for s, c, name in ((pub, ORANGE, "As published"), (adj, BLUE, "Curtailed wind\nadded back")):
        ax.annotate(f"{s.iloc[-1]:.1f}%", (s.index[-1], s.iloc[-1]), (14, 0), textcoords="offset points", va="center", fontsize=15, fontweight="semibold", color=INK)
        ax.annotate(name, (s.index[-1], s.iloc[-1]), (14, -15), textcoords="offset points", va="top", fontsize=10.5, color=SOFT, linespacing=1.3)
    ax.annotate(f"{pub.iloc[0]:.1f}%", (pub.index[0], pub.iloc[0]), (0, 12), textcoords="offset points", ha="center", fontsize=11, color=INK)
    ax.annotate(f"{adj.iloc[0]:.1f}%", (adj.index[0], adj.iloc[0]), (0, -22), textcoords="offset points", ha="center", fontsize=11, color=INK)
    ax.set_ylim(0, 18); ax.set_yticks(range(0, 19, 3), [f"{v}%" for v in range(0, 19, 3)])
    ax.set_xticks(list(pub.index)); ax.set_xlim(2021.85, 2025.05)
    ax.grid(axis="y", color=GRID, lw=.8); ax.set_axisbelow(True)
    ax.tick_params(length=0, colors=SOFT, labelsize=11, pad=6)
    for k, s in ax.spines.items(): s.set_visible(k == "bottom"); s.set_color(AXIS)
    fig.text(.03, .955, "Alberta's worst wind shortfalls grew,\nbut the forecast wasn't the main reason", fontsize=18, fontweight="semibold", color=INK, va="top", linespacing=1.05)
    fig.text(.03, .825, "Shortfall below forecast that was exceeded in 5% of hours, as a share of installed wind capacity", fontsize=10.5, color=SOFT, va="top")
    fig.text(.03, .125, "Shortfall is forecast minus actual output, by hour. The curtailment adjustment covers transmission constraints only,\nnot supply surplus. Forecasts are day-ahead (confirmed for March 2023 to March 2025, assumed otherwise).\nSource: Alberta Electric System Operator (AESO) data, own calculations.", fontsize=8.2, color=SOFT, va="top", linespacing=1.45)
    fig.savefig(out, facecolor="white")
    print(pub.round(1).to_dict(), adj.round(1).to_dict())

if __name__ == "__main__": main(*sys.argv[1:4])
