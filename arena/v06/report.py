"""Audit the complete matched matrix and reproduce the published scores with Python alone."""
import argparse
import csv
import gzip
import itertools
import math
import random
from pathlib import Path
from statistics import fmean

ROOT = Path(__file__).resolve().parent
MODES = "pool feedback budget cost default adaptive gradient aimd pid scrapy aws fixed32 fixed64 vegas".split()
SCENES = {
    "wire": "cold warm drift noise slow congestion writer fault sip queue slowdown recovery".split(),
    "fifo": "base warm tail mixed server cpu disk dense jump".split(),
}
SIZES = (200, 2000, 10000)
SEEDS = range(81001, 81007)


def load(path):
    cells = {(m, s, n, h): {} for m, scenes in SCENES.items()
             for s, n, h in itertools.product(scenes, SIZES, SEEDS)}
    opener = gzip.open if path.suffix == ".gz" else open
    with opener(path, "rt", encoding="utf8") as stream:
        for row in csv.DictReader(stream):
            n, h = int(row["jobs"]), int(row["seed"])
            m, s, mode = row["model"], row["scene"], row["mode"]
            cell = cells[m, s, n, h]
            if mode not in MODES or mode in cell:
                raise ValueError(row)
            retries = len({*range(96, n, 223), n-2}) if s == "fault" else 0
            counts = list(map(int, row["by_pool"].split()))
            t, rate, active, p95, drain = (float(row[k]) for k in
                                         ("seconds", "rows_s", "active", "p95_s", "drain_s"))
            rows, peak = int(row["rows"]), int(row["peak"])
            if not (all(math.isfinite(x) and x > 0 for x in (t, rate, active, p95, drain))
                    and 0 < rows and math.isclose(t*rate, rows) and max(p95, drain) <= t
                    and int(row["attempts"]) == sum(counts) == n + retries
                    and int(row["retries"]) == retries and len(counts) == 8 and min(counts) >= 0
                    and 0 < int(row["max60"]) <= 192 and 0 < int(row["slot_peak"]) <= 10
                    and active <= peak <= 80):
                raise ValueError(row)
            cell[mode] = (t, active, p95, retries, rows)
    for key, cell in cells.items():
        if set(cell) != set(MODES) or len({x[-1] for x in cell.values()}) != 1:
            raise ValueError(key)
    return cells


def scores(cells):
    rng = random.Random(81299)
    draws = [rng.choices(range(len(SEEDS)), k=len(SEEDS)) for _ in range(5000)]
    for model, scene in [("all", "all"), *((m, "all") for m in SCENES),
                         *((m, s) for m in SCENES for s in SCENES[m])]:
        for size in (0, *SIZES):
            keys = [k for k in cells if model in ("all", k[0]) and scene in ("all", k[1])
                    and size in (0, k[2])]
            group = []
            for mode in MODES:
                measures = [[] for _ in SEEDS]
                wins = losses = retries = 0
                for k in keys:
                    cell = cells[k]
                    t, active, p95, r, _ = cell[mode]
                    base = cell["pool"][0]
                    wins += base < t - 1e-9
                    losses += base > t + 1e-9
                    retries += r
                    w = 1/len(SCENES[k[0]]) if model == "all" else 1
                    measures[k[3]-SEEDS.start].append((w, math.log(t/cell["fixed32"][0]),
                                                        100*(1-base/t), 100*(t/base-1),
                                                        active, p95, t))
                def weighted(values):
                    weights, *columns = zip(*values)
                    return [math.fsum(x*w for x, w in zip(col, weights))/math.fsum(weights)
                            for col in columns]
                per_seed = [weighted(v) for v in measures]
                logt, saving, speed, busy, tail, seconds = map(fmean, zip(*per_seed))
                boot = sorted(sum(per_seed[i][1] for i in draw)/len(SEEDS) for draw in draws)
                group.append(dict(model=model, scene=scene, jobs=size or "all", mode=mode,
                                  index=100*math.exp(logt), pool_saved_pct=saving,
                                  lo=boot[125], hi=boot[4874], pool_speed_pct=speed,
                                  active=busy, p95_s=tail, mean_s=seconds, retries=retries,
                                  pool_w=wins, ties=len(keys)-wins-losses, pool_l=losses))
            for rank, row in enumerate(sorted(group, key=lambda x: x["index"]), 1):
                yield dict(rank=rank, **{k: round(v, 7) if isinstance(v, float) else v
                                         for k, v in row.items()})


def write(directory, rows):
    directory.mkdir(exist_ok=True, parents=True)
    for name in ("summary", "scenarios"):
        with (directory / (name + ".csv")).open("w", newline="", encoding="utf8") as out:
            writer = csv.DictWriter(out, fieldnames=list(rows[0]), lineterminator="\n")
            writer.writeheader()
            writer.writerows(r for r in rows if (r["scene"] == "all") == (name == "summary"))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", nargs="?", type=Path, default=ROOT / "trials.csv.gz")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = list(scores(load(args.path)))
    if args.out:
        write(args.out, result)
    for r in result:
        if r["model"] == r["jobs"] == "all":
            print(r["rank"], r["mode"], r["index"], r["pool_saved_pct"], r["lo"], r["hi"])
        if r["mode"] == "adaptive" and r["jobs"] != "all" and r["scene"] != "all" and r["pool_saved_pct"] < -5:
            print("Slowdown", r["model"], r["scene"], r["jobs"], r["pool_saved_pct"])
