"""Validate the full grid, calculate paired comparisons and draw the scorecard."""
import csv
from itertools import product
from statistics import median

import numpy as np
from .run import ROOT, CASES, SEEDS, TIERS, NAMES, PAGES, write

CELLS = list(product(TIERS, CASES))
METRICS = ("seconds", "rows_min", "p95_s", "mean_active", "peak", "rejected")
PEERS = list(NAMES)[1:]


def load(root=ROOT, seeds=SEEDS):
    with (root/"trials.csv").open() as f:
        records = list(csv.DictReader(f))
    index = {(float(d["tier"]), d["case"], int(d["seed"]), d["mode"]): d for d in records}
    if len(index) != len(records) or set(index) != set(product(TIERS, CASES, seeds, NAMES)):
        raise ValueError("Incomplete, duplicated or unexpected keys")
    for seed in seeds:
        if len({r["rows"] for r in records if int(r["seed"]) == seed}) != 1:
            raise ValueError("Unmatched page content")
    for r in records:
        if (int(r["pages"]) != PAGES or int(r["peak"]) > 80 or float(r["seconds"]) <= 0
                or not np.isclose(float(r["rows_min"]), 60*int(r["rows"])/float(r["seconds"]),
                                  rtol=1e-7)):
            raise ValueError(r)
    return index


def saving(ratios):
    return 100*(1-np.exp(np.log(ratios).mean(axis=-1)))


def score(index, seeds=SEEDS):
    summary, overall = [], []
    bootstrap = np.random.default_rng(218).integers(0, len(seeds), (5000, len(seeds)))
    for mode in NAMES:
        data = np.array([[float(index[t, c, s, "flux"]["seconds"]) /
                          float(index[t, c, s, mode]["seconds"]) for s in seeds] for t, c in CELLS])
        ratios = np.median(data, axis=1)
        intervals = np.median(data[:, bootstrap], axis=2).T
        lo, hi = np.percentile(saving(intervals), [2.5, 97.5])
        win, loss = int((ratios < .99).sum()), int((ratios > 1.01).sum())
        rest = [i for i, (_, c) in enumerate(CELLS) if c != "congestion"]
        overall.append(dict(mode=mode, **{str(t): saving(ratios[i*8:i*8+8])
                                         for i, t in enumerate(TIERS)},
                            all_pct=saving(ratios), low=lo, high=hi, ex_congestion=saving(ratios[rest]),
                            wins=win, ties=len(CELLS)-win-loss, losses=loss))
        for i, (t, case) in enumerate(CELLS):
            records = [index[t, case, seed, mode] for seed in seeds]
            vals = {k: median(float(r[k]) for r in records) for k in METRICS}
            ci = np.percentile(100*(1-intervals[:, i]), [2.5, 97.5])
            summary.append(dict(tier=t, case=case, mode=mode, **vals,
                                flux_saves_pct=100*(1-ratios[i]), low=ci[0], high=ci[1]))
    return summary, overall


def plot(summary, overall, root=ROOT, version="v0.2.0", count=6):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib.colors import LinearSegmentedColormap
    from matplotlib.patches import FancyBboxPatch
    ink, muted, green, rust = "#102c43", "#526a7f", "#00684f", "#a73c20"
    fig = plt.figure(figsize=(12, 11.7), facecolor="white")
    fig.text(.04,.958, f"FluxOptima    /    {version}     +     Controller benchmarks", color=green,
             fontsize=12, weight="bold")
    fig.text(.04,.906, "Batch time saved against each controller", color=ink,
             fontsize=24, weight="bold")
    fig.text(.04,.874, f"12,000 pages per run    ·    {count} matched seeds    ·    Positive values favor FluxOptima",
             color=muted, fontsize=13)
    ax = fig.add_axes([.245,.082,.73,.735])
    ax.set(xlim=(0,6), ylim=(26.9,-1.1))
    ax.axis("off")
    cmap = LinearSegmentedColormap.from_list("score", ["#a43622","#f7c1a6","#f6f8fb","#97ddc7","#006551"])
    panel = {(r["tier"],r["case"],r["mode"]):r["flux_saves_pct"] for r in summary}
    scores = {r["mode"]:r["all_pct"] for r in overall}
    labels = ["Fast", "Slow", "Latency shift", "Congestion", "Mixed pools", "HTTP 429", "Outage", "Slow writer"]
    for j, name in enumerate(["adaptive-\nconcurrency", "Netflix\nGradient2", "Netflix\nAIMD", "AdaptivePID", "Scrapy\nAutoThrottle", "Botocore\nadaptive"]):
        ax.text(j+.5,-.74,name,ha="center",va="center",weight="bold",fontsize=11,color=ink)
    for i in range(25):
        y = i + (i//8)*.48
        if i < 24:
            t, c = CELLS[i]
            if i % 8 == 0:
                ax.text(-1.44,y+.45,f"{t:.1f}×",fontsize=12,color=green,weight="bold",va="center")
            label = labels[i%8]
        else:
            label = "All 24 settings"
        ax.text(-.09,y+.45,label,ha="right",va="center",fontsize=11.3,color=ink,
                weight="bold" if i==24 else "normal")
        for j, m in enumerate(PEERS):
            x = scores[m] if i==24 else panel[t,c,m]
            v = np.clip(np.arcsinh(x/5)/np.arcsinh(50/5),-1,1)
            color = ink if i==24 else cmap((v+1)/2)
            ax.add_patch(FancyBboxPatch((j+.02,y),.96,.91,boxstyle="round,pad=0,rounding_size=0.065",
                                        lw=0,facecolor=color))
            fg = "white" if i==24 or abs(v)>.745 else ink
            ax.text(j+.5,y+.46, "0.0%" if abs(x)<.05 else f"{x:+.1f}%",fontsize=11.1,
                    ha="center",va="center",color=fg,weight="bold" if i==24 else "normal")
    fig.text(.04,.036,"Rows show median paired savings. The last row uses the geometric mean of 24 time ratios.",
             color=muted, fontsize=11)
    fig.text(.04,.014,"Service-time multipliers apply before writer queues and outages. Color intensity is nonlinear.",
             color=muted, fontsize=11)
    fig.savefig(root/"matrix.png", dpi=155)
    plt.close(fig)
    fig = plt.figure(figsize=(11.5, 6.25), facecolor="white")
    fig.text(.036,.913,"How much does congestion change the result?",fontsize=22,weight="bold",color=ink)
    fig.text(.036,.846,"Batch time saved by FluxOptima    /    Positive values favor FluxOptima",fontsize=13,color=muted)
    ax = fig.add_axes([.24,.11,.724,.60])
    ax.spines[:].set_visible(False)
    ax.set_xlim(-2,31)
    ax.set_ylim(5.53,-.6)
    ax.set_yticks([])
    ax.set_xticks([0,5,10,15,20,25,30], [f"{i}%" for i in range(0,31,5)])
    ax.tick_params(axis="x", length=0, labelcolor=muted, labelsize=11)
    ax.grid(axis="x",color="#e4ebee",lw=.8)
    ax.set_axisbelow(True)
    ax.axvline(0, color=muted, lw=1)
    for i, r in enumerate(sorted(overall[1:],key=lambda d:-d["all_pct"])):
        ax.text(-2.6,i,NAMES[r["mode"]],ha="right",va="center",color=ink,fontsize=12,weight="bold")
        for j,(key,label,color) in enumerate([("all_pct","All 24 settings",green),
                                              ("ex_congestion","21 without backend congestion","#547396")]):
            x,y = r[key],i+(j-.5)*.36
            ax.barh(y,x,height=.29,color=color,label=label if i==0 else None)
            ax.text(max(0,x)+.3,y,f"{x:+.2f}%",va="center",fontsize=10.4,color=color if x>=0 else rust,weight="bold")
    ax.legend(loc="lower left",bbox_to_anchor=(0,1),ncol=2,frameon=False,fontsize=11,labelcolor=ink)
    fig.text(.036,.018,f"Simulated API    ·    12,000 pages per run    ·    Equal weights across settings    ·    {count} paired seeds",color=muted,fontsize=11)
    fig.savefig(root/"overview.png", dpi=155)
    plt.close(fig)


def main(root=ROOT, seeds=SEEDS, version="v0.2.0"):
    summary, overall = score(load(root, seeds), seeds)
    for name, data in (("summary", summary), ("scores", overall)):
        write(root/(name+".csv"), [{k: round(float(v), 6) if isinstance(v, (np.floating, float))
                                    else v for k, v in row.items()} for row in data])
    plot(summary, overall, root, version, len(seeds))


if __name__ == "__main__":
    main()
