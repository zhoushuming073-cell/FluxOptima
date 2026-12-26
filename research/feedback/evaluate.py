"""Generate support diagnostics and paired holdout statistics, from this folder."""
import csv
import gzip
from pathlib import Path

import numpy as np
from scipy.optimize import linprog

from model import DIMS, SCENES, OBS, episode, fit, predict
from run import save, Policy, policies

ROOT = Path("results")
SEEDS = range(1000, 1024)


def distance(x, pool):
    n = len(pool)
    a = np.vstack((pool.T, -pool.T))
    problem = linprog(np.r_[np.zeros(n), 1.], np.c_[a, -np.ones(len(a))],
                      np.r_[x, -x], [np.r_[np.ones(n), 0.]], [1.])
    if not problem.success:
        raise RuntimeError(problem.message)
    return problem.fun


def support():
    model = fit()
    mean, sd, pool, _ = model
    rows = []
    for seed in SEEDS:
        for scene in SCENES:
            x, y = episode(seed, scene, OBS)
            p = predict(x, model)
            for t in range(0, OBS, 20):
                z = (x[t]-mean)/sd
                d = [distance(z[:k], pool[:, :k]) for k in DIMS]
                if min(np.diff(d)) < -1e-7:
                    raise AssertionError("non-nested support")
                wrong = np.sign(p[t, 0, 3]-p[t, 0, 1]) != np.sign(y[t, 3]-y[t, 1])
                rows.append(dict(seed=seed, scene=scene, step=t, error=int(wrong),
                                 **{f"r{k}": v for k, v in zip(DIMS, d)}))
    save(ROOT/"support.csv.gz", rows)
    for k in DIMS:
        d = np.array([r[f"r{k}"] for r in rows])
        print("H8", k, len(d), (d <= .5).sum())
    diff = []
    labels = [[], [], []]
    for seed in SEEDS:
        parts = [[], [], []]
        for r in rows:
            if r["seed"] == seed:
                i = int(r["r3"] > .25) + int(r["r3"] > .5)
                parts[i].append(r["error"])
                labels[i].append(r["error"])
        if parts[0] and parts[1]:
            diff.append(np.mean(parts[0])-np.mean(parts[1]))
    print("H13", [(len(g), round(float(np.mean(g)), 5)) for g in labels],
          len(diff), interval(diff) if diff else "NA")


def interval(x, ratio=False):
    x = np.array(x)
    if x.ndim > 1:
        x = x.mean(1)
    draws = np.random.default_rng(963).choice(x, (5000, len(x))).mean(1)
    result = np.r_[x.mean(), np.quantile(draws, [.025, .975])]
    return np.round(100*np.expm1(result) if ratio else result, 5)


def evaluate():
    with gzip.open(ROOT/"holdout_v2.csv.gz", "rt") as f:
        data = list(csv.DictReader(f))
    panel = {}
    for r in data:
        p = Policy(r["version"], int(r["dim"]), float(r["q"]), float(r["delay"]),
                   r["dea"] == "True", int(r["fixed"]))
        panel[int(r["seed"]), r["scene"], p] = r
    configs = policies("v2")+[Policy("v1")]
    assert len(data) == len(panel) == len(configs)*len(SEEDS)*len(SCENES)

    def values(p, key="seconds"):
        return np.array([[float(panel[s, c, p][key]) for c in SCENES] for s in SEEDS])

    for p in configs:
        assert np.all(values(p) > 0)
    mse = values(Policy("v0", 16, 0, 0), "mse")-values(Policy("v0", 3, 0, 0), "mse")
    print("H9", interval(mse[:, :2]), interval(mse[:, 2:]))
    a = values(Policy("v2"))
    for b in [Policy("v2", 16, 15), Policy("v2", 3, 15), Policy("v2", dea=False),
              Policy("v1"), Policy("v2", 16), Policy("v0", 3, 0, 0),
              Policy("fixed", fixed=32), Policy("fixed", fixed=80)]:
        print("paired", b, interval(np.log(a/values(b)), True))
    for delay in [.5, 15]:
        print("H11", delay, [round(float(np.exp(np.log(values(Policy("v2", k, 1, delay))).mean())), 4)
                              for k in DIMS])
    rel = (a / values(Policy("v2", 16, 15)) - 1)[:, 2:].ravel()
    print("H12", interval(np.log1p(rel).reshape(-1, 2), True),
          100*np.mean(rel), 100*np.sort(rel)[-int(np.ceil(len(rel)*.1)):].mean())
    for b in [Policy("v2"), Policy("v1"), Policy("v2", dea=False), Policy("v2", 16, 15)]:
        print(b, np.exp(np.log(values(b)).mean()),
              [round(float(values(b, k).mean()), 3) for k in ("avg_cap", "switches", "mse", "frontier_mae")])


if __name__ == "__main__":
    evaluate()
    support()
