"""Run from this directory. Held-out evaluations require an explicit frozen version."""
import argparse
import csv
import gzip
from dataclasses import dataclass
from pathlib import Path
import numpy as np
from model import C, DIMS, SCENES, H, TOP, PAGES, OBS, STEPS, fit, episode, frontier, choose, predict


@dataclass(frozen=True)
class Policy:
    version: str
    dim: int = 3
    q: float = 1.
    delay: float = .5
    dea: bool = True
    fixed: int = 0


def policies(champion):
    return ([Policy(champion, k, q, d) for k in DIMS
             for q in (.5, 1., 2., 5., 15., 30.) for d in (.5, 5., 15.)]
            + [Policy("v0", k, 0., 0.) for k in DIMS]
            + [Policy(champion, dea=False), Policy("fixed", fixed=32),
               Policy("fixed", fixed=80)])


def update(error, idx, a, residual, versions, age):
    """Only measured actions can update the residual state."""
    old = error[idx, a]
    error[idx, a] = old + .55*(residual-old)


def simulate(pred, truth, configs, trace=None):
    """One stream, many policies. Model only receives the disclosed inputs."""
    size = len(configs)
    rows = np.arange(size)
    dim = np.array([DIMS.index(p.dim) for p in configs])
    q = np.array([int(p.q/H) for p in configs])
    delay = np.array([int(p.delay/H) for p in configs])
    versions = np.array([p.version for p in configs])
    dea = np.array([p.dea for p in configs])
    fixed = np.array([p.fixed for p in configs])
    remain = np.full(size, PAGES)
    elapsed = np.zeros(size)
    switches = np.zeros(size, int)
    occupied = np.zeros(size)
    sq, fe = np.zeros(size), np.zeros(size)
    error = np.zeros((size, len(C)))
    history = np.zeros((delay.max()+2, size, 2))
    prev = np.zeros(size, int)
    for t in range(len(truth)):
        live = remain > 0
        if not live.any() and t >= OBS:
            break
        # Query end boundary t-delay, including only samples already published.
        end = t-delay
        idx = np.where(live & (q > 0) & (end > 0) & (end % np.maximum(q, 1) == 0))[0]
        if idx.size:
            record = history[(end[idx]-1) % len(history), idx]
            update(error, idx, record[:, 0].astype(int), record[:, 1], versions, delay)
        prior = pred[t, dim]
        p = np.clip(prior+error, 1., TOP)
        f = frontier(p)
        a = np.where(fixed, np.searchsorted(C, fixed), choose(p, f, dea))
        # Avoid paying for small rank reversals inside a 5% service band.
        if t:
            stay = (versions == "v2") & (p[rows, prev] >= .95*p.max(axis=1))
            a = np.where(stay, prev, a)
        if trace is not None:
            trace.append((a.copy(), p.copy()))
        # Scoring and simulated outcomes are downstream of the decision.
        if t < OBS:
            sq += np.mean((p-truth[t])**2, axis=1)
            fe += np.mean(abs(f-frontier(truth[t])), axis=1)
        changed = (t > 0) & (a != prev) & live
        switches += changed
        service = truth[t, a]
        rate = service * (1-.12*changed)
        dt = np.minimum(H, remain/rate)
        elapsed += dt
        occupied += dt*C[a]
        remain = np.maximum(0., remain-H*rate)
        history[t % len(history), :, 0] = a
        history[t % len(history), :, 1] = service-prior[rows, a]
        prev = a
    if np.any(remain > 0) or len(truth) < OBS:
        raise RuntimeError("Unfinished or insufficient simulation")
    return [dict(seconds=elapsed[i], avg_cap=occupied[i]/elapsed[i],
                 switches=int(switches[i]), mse=sq[i]/OBS if not fixed[i] else "",
                 frontier_mae=fe[i]/OBS if not fixed[i] else "") for i in rows]


def trial(model, seed, scene, conf):
    x, y = episode(seed, scene, STEPS)
    pred = predict(x, model)
    return [dict(seed=seed, scene=scene, **vars(p), **stats)
            for p, stats in zip(conf, simulate(pred, y, conf))]


def save(path, data):
    import io
    with path.open("wb") as f, gzip.GzipFile(fileobj=f, mode="wb", mtime=0) as g:
        with io.TextIOWrapper(g, encoding="utf8", newline="") as out:
            writer = csv.DictWriter(out, fieldnames=data[0].keys(), lineterminator="\n")
            writer.writeheader()
            writer.writerows(data)


def run(split, champion, destination):
    config = policies(champion)
    if split == "holdout":
        config.append(Policy("v1" if champion == "v2" else "v2"))
    seeds = range(100, 106) if split == "dev" else range(1000, 1024)
    model = fit()
    all_rows = []
    for seed in seeds:
        for scene in SCENES:
            all_rows.extend(trial(model, seed, scene, config))
        print(seed, len(all_rows), flush=True)
    destination.mkdir(exist_ok=True, parents=True)
    save(destination/f"{split}_{champion}.csv.gz", all_rows)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("split", choices=["dev", "holdout"])
    ap.add_argument("version", choices=["v1", "v2"])
    ap.add_argument("--output", type=Path, default=Path("results"))
    args = ap.parse_args()
    if args.split == "holdout" and args.version != "v2":
        ap.error("v2 selected on development data")
    run(args.split, args.version, args.output)
