# makes the charts in this folder, run from the repo root
import sys
import pandas as pd
import matplotlib.pyplot as plt
sys.path.insert(0, "backtest")
from curtailment import join

df, constrained = join("data/archive", "data/curtailment")
df = df[df.cut.notna()]  # constraint file stops at end of 2025
df["miss"] = (df.OPT - df.ACTUAL) / df.MCR * 100
df["miss_adj"] = (df.OPT - df.ACTUAL - df.cut) / df.MCR * 100

# 95th percentile shortfall by year
p95 = df.groupby("year")[["miss", "miss_adj"]].quantile(0.95)
p95.columns = ["As published", "Curtailed wind added back"]
print(p95)
ax = p95.plot.bar(rot=0, figsize=(8, 5))
for bars in ax.containers:
    ax.bar_label(bars, fmt="%.1f")
ax.set_xlabel("")
ax.set_ylabel("Shortfall, % of installed capacity")
ax.set_title("How far wind fell below forecast (95th percentile hour)")
ax.set_ylim(0, 20)
ax.legend(loc="upper left")
plt.tight_layout()
plt.savefig("charts/shortfall_p95.png", dpi=150)
plt.close()

# wind held back by transmission
gwh = constrained[constrained["Fuel Type"] == "WIND"].copy()
gwh["year"] = pd.to_datetime(gwh["Date (MPT)"], format="mixed").dt.year
gwh = gwh[gwh.year >= 2022].groupby("year").Constrained_MW.sum() / 1000
print(gwh)
ax = gwh.plot.bar(rot=0, figsize=(8, 5))
ax.bar_label(ax.containers[0], fmt="%.0f")
ax.set_xlabel("")
ax.set_ylabel("GWh")
ax.set_title("Alberta wind held back by transmission constraints")
plt.tight_layout()
plt.savefig("charts/curtailed_gwh.png", dpi=150)
plt.close()

# one bad day
day = df[df.local.dt.strftime("%Y-%m-%d") == "2025-10-26"]
hr = day.local.dt.hour
plt.figure(figsize=(8, 5))
plt.plot(hr, day.OPT, label="Forecast")
plt.plot(hr, day.ACTUAL, label="Actual")
plt.plot(hr, day.ACTUAL + day.cut, "--", label="Actual + curtailed")
plt.ylim(0, 5000)
plt.xticks(range(0, 24, 3))
plt.xlabel("Hour starting")
plt.ylabel("MW")
plt.title("Alberta wind, October 26, 2025")
plt.legend(loc="lower left")
plt.grid(alpha=0.3)
plt.tight_layout()
plt.savefig("charts/oct_26_2025.png", dpi=150)
plt.close()

# cost, read from results_cost.txt because prices after July 2025 need an API key
for line in open("backtest/results_cost.txt"):
    if line.startswith("cost_m"):
        cost = [float(x) for x in line.split()[1:]]
        break
plt.figure(figsize=(8, 5))
bars = plt.bar(["2022", "2023", "2024", "2025", "2026\n(to Nov)"], cost)
plt.bar_label(bars, fmt="%.0f")
plt.ylabel("$ million")
plt.title("Wind shortfall x pool price")
plt.tight_layout()
plt.savefig("charts/cost.png", dpi=150)
