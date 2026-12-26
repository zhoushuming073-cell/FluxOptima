"""Rebuild both scorecards, paired intervals and the release gates."""
import csv
from itertools import product
from statistics import median
import numpy as np

from arena.v02 import report as suite
from . import run, stress
from .run import ROOT, write


def read(name, keys):
    with (ROOT/name).open() as f:
        rows = list(csv.DictReader(f))
    data = {keys(r): r for r in rows}
    if len(data) != len(rows):
        raise ValueError(f"Duplicate keys in {name}")
    return data


def panel():
    data = read("stress.csv", lambda r: (r["case"], int(r["seed"]), r["mode"]))
    if set(data) != set(product(stress.CASES, stress.SEEDS, stress.LOCAL + stress.PEERS)):
        raise ValueError("Missing or extra stress cells")
    for (case, seed, _), r in data.items():
        if (int(r["pages"]) != stress.PAGES or int(r["peak"]) > 80
                or r["rows"] != data[case, seed, "current"]["rows"]
                or float(r["seconds"]) < stress.STOP or float(r["post_pps"]) <= 0
                or not np.isclose(float(r["post_util"]), float(r["post_pps"])/stress.PACED_PPS,
                                  rtol=0., atol=.000001)):
            raise ValueError(r)
    return data


def paired(data, cases, metric, mode):
    ratios = [[float(data[c, s, "current"][metric])/float(data[c, s, mode][metric])
               for c in cases] for s in stress.SEEDS]
    values = np.log(ratios).mean(axis=1)
    rng = np.random.default_rng(327)
    draws = rng.choice(values, (5000, len(values))).mean(axis=1)
    return 100*np.expm1(np.r_[values.mean(), np.quantile(draws, [.025, .975])])


def regression(current, export=False):
    reference = read("reference.csv", lambda r: (float(r["tier"]), r["case"], int(r["seed"])))
    if set(reference) != set(product(run.TIERS, run.CASES, run.SEEDS)):
        raise ValueError("Reference grid")
    ratios, comparisons = [], []
    for t, c in suite.CELLS:
        cell = []
        for seed in run.SEEDS:
            r, old = current[t,c,seed,"flux"], reference[t,c,seed]
            if r["rows"] != old["rows"] or r["pages"] != old["pages"] or old["mode"] != "flux":
                raise ValueError("Unmatched reference")
            cell.append(float(r["seconds"])/float(old["seconds"]))
        ratios.append(median(cell))
        paired_delta = {}
        for metric in ("seconds", "p95_s", "mean_active"):
            paired_delta[metric+"_change_pct"] = round(100*(median(
                float(current[t,c,s,"flux"][metric])/float(reference[t,c,s][metric])
                for s in run.SEEDS)-1), 6)
        comparisons.append(dict(tier=t, case=c, **paired_delta))
    if export:
        write(ROOT/"regression.csv", comparisons)
    return -suite.saving(np.array(ratios))


def diagnostics():
    data = panel()
    effects, metrics = [], []
    for mode in stress.LOCAL + stress.PEERS:
        for case in stress.CASES:
            values = [data[case,s,mode] for s in stress.SEEDS]
            metrics.append(dict(case=case, mode=mode, **{
                key: round(median(float(v[key]) for v in values), 6)
                for key in ("post_pps", "early_pps", "late_pps", "post_util", "seconds",
                            "p95_s", "mean_active", "rows_min")}))
        if mode != "current":
            for cases in [(c,) for c in stress.CASES]+[("drift","steps")]:
                for metric in ("post_pps", "seconds", "early_pps", "p95_s"):
                    value, low, high = paired(data, cases, metric, mode)
                    effects.append(dict(cases="+".join(cases), versus=mode, metric=metric,
                                        change_pct=round(value, 6), low=round(low, 6), high=round(high, 6)))
    write(ROOT/"effects.csv", effects)
    write(ROOT/"stress_summary.csv", metrics)
    return data


def gates(data, current):
    main = paired(data, ("drift","steps"), "post_pps", "prior")
    individual = [paired(data, (c,), "post_pps", "prior")[0] for c in ("drift","steps")]
    busy = paired(data, ("busy",), "seconds", "prior")[0]
    overall = regression(current)
    print("Recovery change and interval (%)", main, "components", individual)
    print("Busy batch change (%)", busy, "standard suite change (%)", overall)
    return main[1] > 2 and min(individual) > 0 and busy <= 2 and overall <= 1


def main():
    if tuple(run.CASES) != tuple(suite.CASES) or run.TIERS != suite.TIERS:
        raise ValueError("New grid requires new aggregation weights")
    suite.main(ROOT, run.SEEDS, "v0.3.0")
    from .figure import draw
    current = suite.load(ROOT, run.SEEDS)
    regression(current, export=True)
    if not gates(diagnostics(), current):
        raise RuntimeError("Release gates failed")
    draw()


if __name__ == "__main__":
    main()
