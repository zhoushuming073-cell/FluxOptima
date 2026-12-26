"""Rebuild the peer scorecard from the validated, matched CSV."""
import argparse
import csv
from itertools import product
from pathlib import Path
from random import Random
from statistics import geometric_mean, median

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
from .run import CASES, NAMES, SEEDS, PAGES, write

SCENES = dict(zip(CASES, ["Fast API", "Slow API", "Latency shift", "Congestion",
                          "Mixed pools", "HTTP 429", "Outage", "Slow writer"], strict=True))
PEERS = list(NAMES)[1:]


def compute(path):
    with path.open() as f:
        raw = list(csv.DictReader(f))
    by_key = {(r["case"], r["mode"], int(r["seed"])): r for r in raw}
    if len(raw) != len(by_key) or set(by_key) != set(product(CASES, NAMES, SEEDS)):
        raise ValueError("Incomplete or duplicated trials")
    results = []
    for case in CASES:
        for seed in SEEDS:
            batch = [by_key[case, m, seed] for m in NAMES]
            if (len({r["rows"] for r in batch}) != 1 or
                    any(int(r["pages"]) != PAGES or float(r["seconds"]) <= 0 for r in batch)):
                raise ValueError("Unmatched batch")
        for mode in NAMES:
            def values(field, m=mode):
                return [float(by_key[case, m, s][field]) for s in SEEDS]
            ratios = [x/y for x, y in zip(values("seconds", "flux"), values("seconds"))]
            rng = Random(4837)
            samples = sorted(100*(1-median(rng.choices(ratios, k=len(SEEDS))))
                             for _ in range(5000))
            metrics = {key: round(median(values(key)), 5) for key in
                       ("seconds", "rows_min", "p95_s", "mean_active", "peak", "rejected")}
            results.append(dict(case=case, mode=mode, **metrics,
                                flux_saves_pct=round(100*(1-median(ratios)), 6),
                                low95=round(samples[125], 6), high95=round(samples[4874], 6)))
    scores = []
    for mode in PEERS:
        rows = [r for r in results if r["mode"] == mode]
        gains = [r["flux_saves_pct"] for r in rows]
        best = max(rows, key=lambda r: r["flux_saves_pct"])
        overall = 100 * (1 - geometric_mean(1 - x/100 for x in gains))
        scores.append(dict(peer=mode, best_case=best["case"], peak_pct=max(gains),
                           overall_pct=round(overall, 5), wins=sum(x > 1 for x in gains),
                           ties=sum(abs(x) <= 1 for x in gains), losses=sum(x < -1 for x in gains)))
    return results, sorted(scores, key=lambda r: -r["peak_pct"])


def signed(x):
    return f"{x:+.1f}%".replace("-", "−")


def plot(scores, target):
    ink, sub, teal, red = "#122c3c", "#496579", "#007c70", "#ae422e"
    fig = plt.figure(figsize=(13, 7.35), facecolor="#f7fafb")
    def label(x, y, text, size=12, color=ink, weight="normal", align="left"):
        fig.text(x, y, text, ha=align, va="center", color=color, fontsize=size, weight=weight)
    def box(x, y, w, h, color):
        fig.add_artist(Rectangle((x, y), w, h, transform=fig.transFigure,
                                 color=color, linewidth=0, zorder=-2))
    box(0, .746, 1, .254, ink)
    label(.04, .943, "FLUXOPTIMA    /    CONCURRENCY ONLY", 12, "#71e2ca", "bold")
    label(.96, .943, "CONTROLLER BENCHMARK     •     SIMULATION", 10, "white", "bold", "right")
    lead = scores[0]
    label(.04, .86, f"{lead['peak_pct']:.1f}% less time", 32, "white", "bold")
    label(.04, .788, f"Best case vs {NAMES[lead['peer']]}  /  {SCENES[lead['best_case']]}", 13, "white")
    label(.96, .86, "560 runs", 24, "white", "bold", "right")
    label(.96, .79, "8 scenarios   ×   10 seeds   ×   7 policies", 12, "white", "normal", "right")
    for x, title in [(.04, "PEER CONTROLLER"), (.285, "BEST SCENARIO"), (.465, "PEAK TIME SAVED"),
                     (.755, "ALL 8"), (.865, "W / T / L")]:
        label(x, .692, title, 10, sub, "bold")
    for i, row in enumerate(scores):
        y = .626 - .081*i
        if i % 2 == 0:
            box(.022, y-.039, .956, .078, "#eaf1f4")
        label(.04, y, NAMES[row["peer"]], 12, ink, "bold")
        label(.285, y, SCENES[row["best_case"]], 12)
        value = row["peak_pct"]
        box(.465, y-.012, .19, .024, "#d5e1e5")
        box(.465, y-.012, .19*max(0, value)/lead["peak_pct"], .024, teal)
        label(.723, y, signed(value), 12, teal, "bold", "right")
        value = row["overall_pct"]
        label(.755, y, signed(value), 12, teal if value >= 0 else red, "bold")
        label(.865, y, f"{row['wins']} / {row['ties']} / {row['losses']}", 12)
    label(.04, .136, "Positive = less time for FluxOptima. Peak is selected separately per peer. All 8 uses the geometric mean of time ratios.", 11, sub)
    label(.04, .083, "12,000 pages per run   •   8 pools at 200 requests/min each   •   Ratio within ±1% counts as a tie   •   Virtual time", 10, sub)
    fig.savefig(target, dpi=150)
    plt.close(fig)


def showcase(results, target):
    """Highlight one common scenario with absolute times for every contender."""
    rows = sorted((r for r in results if r["case"] == "congestion"), key=lambda r: r["seconds"])
    ink, teal, sub = "#112d40", "#00776b", "#486477"
    fig = plt.figure(figsize=(13, 7.3), facecolor="white")
    def text(x, y, content, size=12, color=ink, weight="normal", ha="left"):
        fig.text(x, y, content, ha=ha, va="center", color=color, fontsize=size, weight=weight)
    def rect(x, y, w, h, color):
        fig.add_artist(Rectangle((x, y), w, h, transform=fig.transFigure,
                                 color=color, linewidth=0, zorder=-2))
    rect(0, .748, 1, .252, ink)
    text(.04, .942, "FLUXOPTIMA    /    CONCURRENCY ONLY", 11, "#6adec7", "bold")
    text(.96, .942, "OFFLINE SIMULATION     •     SELECTED SCENARIO", 10, "white", "bold", "right")
    text(.04, .862, "Batch time under shared congestion", 26, "white", "bold")
    text(.04, .79, "12,000 pages   /   8 independent quota pools   /   10 paired seeds   /   lower is better", 13, "white")
    text(.04, .689, "CONTROLLER", 10, sub, "bold")
    text(.257, .689, "MEDIAN COMPLETION TIME", 10, sub, "bold")
    text(.955, .689, "TIME SAVED BY FLUXOPTIMA", 10, sub, "bold", "right")
    for i, r in enumerate(rows):
        y = .622 - .073*i
        own = r["mode"] == "flux"
        color = teal if own else ink
        text(.04, y, NAMES[r["mode"]], 12, color, "bold" if own else "normal")
        w = r["seconds"] / rows[-1]["seconds"] * .437
        rect(.257, y-.017, w, .034, teal if own else "#acc4d3")
        text(.269+w, y, f"{r['seconds']:,.1f} s", 12, color, "bold")
        text(.93, y, "—" if own else f"{r['flux_saves_pct']:.1f}%", 12, color, "bold", "right")
    text(.04, .105, "Paired median savings. This model penalizes more than 36 concurrent requests. No actual provider traffic.", 11, sub)
    text(.04, .055, "FluxOptima ranked first outright in this scenario, tied in one and trailed the leader in six. See the eight-scenario report.", 10, sub)
    fig.savefig(target, dpi=150)
    plt.close(fig)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("arena/results"))
    root = parser.parse_args().output
    results, scores = compute(root / "trials.csv")
    write(root / "summary.csv", results)
    write(root / "scores.csv", scores)
    plot(scores, root / "scorecard.png")
    showcase(results, root / "congestion.png")
