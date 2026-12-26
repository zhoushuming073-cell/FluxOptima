"""Validate matched trials and rebuild summary.csv and plots without rerunning jobs."""
import argparse
import csv
from pathlib import Path
from random import Random
from statistics import median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.colors import LinearSegmentedColormap, TwoSlopeNorm
from matplotlib.ticker import PercentFormatter, MaxNLocator

from .run import CASES, MODES, write

SCENES = ("Fast API", "Slow API", "RTT shift", "Congestion", "Mixed pools",
          "HTTP 429", "Outage", "Slow writer")
LABELS = ("Fixed 16", "Fixed 32", "Fixed 64", "Fixed 80", "AIMD rule", "Vegas rule",
          "adaptive-concurrency", "Flux / pools only", "Flux / concurrency only", "FluxOptima")
INK, MUTED, TEAL, RUST = "#142c42", "#4a6071", "#006c64", "#ad4025"


def summarize(path):
    with path.open() as src:
        raw = list(csv.DictReader(src))
    data = {(r["case"], r["mode"], int(r["seed"])): r for r in raw}
    seeds = sorted({k[2] for k in data})
    if (not seeds or len(data) != len(raw) or len(data) != len(CASES)*len(MODES)*len(seeds)
            or len({r["pages"] for r in raw}) != 1):
        raise ValueError("Expect a complete rectangular benchmark with unique trials")
    result = {}
    for case in CASES:
        for seed in seeds:
            if len({data[case, mode, seed]["rows"] for mode in MODES}) != 1:
                raise ValueError("Mismatched useful data")
        for mode in MODES:
            def values(field, mode=mode):
                return [float(data[case, mode, s][field]) for s in seeds]
            def paired(ref):
                return [100*(a/b - 1) for a, b in zip(values("seconds"), values("seconds", ref))]
            row = dict(case=case, mode=mode, n=len(seeds), pages=int(raw[0]["pages"]))
            for field in ("seconds", "rows_min", "p95_s", "rejected", "mean_active", "peak"):
                row[field] = round(median(values(field)), 4)
            row["vs_fixed32_pct"] = round(median(paired("fixed32")), 4)
            # Positive = full takes longer than the policy on this row.
            diffs = [100*(a/b - 1) for a, b in zip(values("seconds", "full"), values("seconds"))]
            rng = Random(723)
            samples = sorted(median(rng.choices(diffs, k=len(seeds))) for _ in range(5000))
            for key, value in (("full_vs_mode_pct", median(diffs)), ("lo95", samples[125]),
                               ("hi95", samples[4874])):
                row[key] = round(value, 4)
            result[case, mode] = row
    return result


def header(fig, title, subtitle):
    fig.text(.036, .93, title, weight="bold", size=21, color=INK)
    fig.text(.037, .88, subtitle, size=11.5, color=MUTED)


def charts(results, root):
    info = results[CASES[0], MODES[0]]
    note = (f"OFFLINE SIMULATION     /     {info['pages']:,} pages per run     /     "
            f"{info['n']} paired seeds     /     8 pools × 200 requests/min")
    fig, ax = plt.subplots(figsize=(14, 7.6))
    fig.subplots_adjust(left=.228, right=.97, top=.775, bottom=.12)
    header(fig, "Batch time relative to fixed 32", "Median paired change in completion time.  Negative is faster.  Outlined cells have the lowest median seconds per column.")
    colors = LinearSegmentedColormap.from_list("change", [TEAL, "#f4f7f8", RUST])
    norm = TwoSlopeNorm(vmin=-50, vcenter=0, vmax=75)
    matrix = [[results[c, m]["vs_fixed32_pct"] for c in CASES] for m in MODES]
    ax.imshow(matrix, cmap=colors, norm=norm, aspect="auto")
    ax.set_xticks(range(len(CASES)), SCENES, fontsize=10, color=INK)
    ax.set_yticks(range(len(MODES)), LABELS, fontsize=11, color=INK)
    ax.xaxis.tick_top()
    ax.tick_params(length=0, pad=9)
    ax.get_yticklabels()[-1].set_weight("bold")
    for j, c in enumerate(CASES):
        best = min(results[c, m]["seconds"] for m in MODES)
        for i, m in enumerate(MODES):
            x = matrix[i][j]
            text = f"{x:+.1f}%" if abs(x) >= .05 else "0.0%"
            dark = x < -30 or x > 45
            win = results[c, m]["seconds"] == best
            ax.text(j, i, text, ha="center", va="center", size=11,
                    color="white" if dark else INK, weight="bold" if win else "normal")
            ax.add_patch(plt.Rectangle((j-.5, i-.5), 1, 1, fill=False, ec="white", lw=2))
            if win:
                ax.add_patch(plt.Rectangle((j-.47, i-.44), .94, .88, fill=False,
                                           ec="white" if dark else INK, lw=1.5))
    ax.spines[:].set_visible(False)
    fig.text(.037, .045, note, size=10, color=MUTED)
    fig.text(.97, .045, "Color clipped at −50% / +75%", ha="right", size=10, color=MUTED)
    fig.savefig(root / "comparison.png", dpi=140)
    plt.close(fig)

    fig, axes = plt.subplots(1, 2, figsize=(13, 6.4), sharey=True)
    fig.subplots_adjust(left=.16, right=.95, top=.74, bottom=.15, wspace=.22)
    header(fig, "What does full tuning add?", "FluxOptima batch time vs each control.  Points show paired medians with 95% bootstrap intervals.  Left of zero is faster.")
    for ax, mode, title in zip(axes, ("concurrency", "adaptive"),
                               ("vs Flux / concurrency only", "vs adaptive-concurrency 0.1.1")):
        ax.set_title(title, color=INK, size=13, weight="bold", pad=14)
        ax.axvline(0, lw=1.3, c=INK)
        ax.set_yticks(range(len(CASES)), SCENES)
        ax.set_ylim(len(CASES)-.5, -.5)
        ax.tick_params(length=0, pad=9, labelcolor=INK, labelsize=11)
        ax.spines[:].set_visible(False)
        ax.xaxis.set_major_locator(MaxNLocator(nbins=6, integer=True))
        ax.xaxis.set_major_formatter(PercentFormatter(100, decimals=0))
        ax.grid(axis="x", color="#dee5e9", lw=.8)
        ax.set_axisbelow(True)
        for y, c in enumerate(CASES):
            row = results[c, mode]
            point = row["full_vs_mode_pct"]
            color = TEAL if point < 0 else RUST
            ax.plot([row["lo95"], row["hi95"]], [y, y], c=color, lw=2.4)
            ax.scatter(point, y, color=color, s=50, zorder=4)
            ax.annotate(f"{point:+.1f}%", (row["hi95"], y), xytext=(8, 0),
                        textcoords="offset points", va="center", color=INK, size=10,
                        bbox=dict(facecolor="white", edgecolor="none", pad=0.4))
        lo, hi = ax.get_xlim()
        ax.set_xlim(lo - .04*(hi-lo), hi + .20*(hi-lo))
    fig.text(.037, .04, note, size=10, color=MUTED)
    fig.savefig(root / "paired.png", dpi=140)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("simulation/results"))
    root = parser.parse_args().output
    results = summarize(root / "trials.csv")
    write(root / "summary.csv", list(results.values()))
    charts(results, root)
