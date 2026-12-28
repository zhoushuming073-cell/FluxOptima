"""Score recorded virtual batches. NumPy is used only for benchmark analysis."""

import csv
import gzip
from collections import defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent
CORE = ("ordinary", "extreme", "guard")
GROUPS = (*CORE, "shift")
SETS = {"core": CORE, "without_extreme": ("ordinary", "guard")}
SIZES = (200, 2000)


def read(name, seeds, count):
    cells = defaultdict(dict)
    with gzip.open(ROOT / name, "rt") as stream:
        for row in csv.DictReader(stream):
            key = (
                row["group"],
                row["model"],
                row["scene"],
                int(row["jobs"]),
                int(row["seed"]),
            )
            mode = row["mode"]
            assert mode not in cells[key]
            assert 0 < float(row["seconds"]) < float("inf")
            assert int(row["attempts"]) == key[3] + int(row["retries"])
            assert int(row["slot_peak"]) <= 10 and int(row["max60"]) <= 192
            assert int(row["peak"]) <= 80
            cells[key][mode] = row
    modes = set(next(iter(cells.values())))
    assert len(modes) == count
    scenarios = {key[:3] for key in cells}
    assert [sum(s[0] == g for s in scenarios) for g in GROUPS] == [3, 6, 10, 4]
    assert set(cells) == {(*s, n, h) for s in scenarios for n in SIZES for h in seeds}
    for pair in cells.values():
        assert set(pair) == modes
        assert (
            len({(r["rows"], r["attempts"], r["retries"]) for r in pair.values()}) == 1
        )
        assert int(pair["dev6"]["changes"]) <= 4
    return cells


def winners():
    with (ROOT / "tuning.csv").open() as file:
        rows = list(csv.DictReader(file))
    assert len({(r["workers"], r["worker_probe_min_ratio"]) for r in rows}) == 48
    return {g: max(rows, key=lambda r: float(r[g]))["mode"] for g in ("save", *GROUPS)}


def score(cells, draws, mode, reference, label, size):
    groups = SETS.get(label, (label,))
    parts = defaultdict(lambda: defaultdict(list))
    for (group, _, _, n, seed), pair in cells.items():
        if group not in groups or (size and n != size):
            continue
        x = pair[mode]
        y = pair[reference[group] if isinstance(reference, dict) else reference]

        def ratio(field):
            return float(x[field]) / float(y[field])

        parts[group][seed].append(
            (
                np.log(ratio("seconds")),
                float(x["changes"]),
                ratio("p95_s") - 1,
                ratio("active") - 1,
            )
        )
    # Equal group weight, then equal weight for scenes and job counts in a group.
    per_group = [
        [np.mean(by_seed[h], axis=0) for h in sorted(by_seed)]
        for by_seed in parts.values()
    ]
    logs, changes, p95, active = np.mean(per_group, axis=0).T
    samples = -100 * np.expm1(logs[draws].mean(axis=1))
    low, high = np.quantile(samples, [0.025, 0.975])
    return dict(
        mode=mode,
        reference="specialists" if isinstance(reference, dict) else reference,
        group=label,
        jobs=size or "both",
        saved_pct=-100 * np.expm1(logs.mean()),
        low_pct=low,
        high_pct=high,
        changes=changes.mean(),
        p95_delta_pct=100 * p95.mean(),
        active_delta_pct=100 * active.mean(),
    )


def results():
    versions = read("versions.csv.gz", range(127001, 127025), 7)
    peers = read("peers.csv.gz", range(125001, 125013), 22)
    best = winners()
    a = np.random.default_rng(127).integers(0, 24, (5000, 24))
    b = np.random.default_rng(906).integers(0, 12, (5000, 12))
    for size in (0, *SIZES):
        for group in (*SETS, *GROUPS):
            for m in ("v06", "dev1", "dev2", "dev3", "dev4", "dev5", "dev6"):
                yield score(versions, a, m, "v06", group, size)
            yield score(versions, a, "dev6", "dev5", group, size)
            for ref in (best["save"], best):
                yield score(peers, b, "dev6", ref, group, size)


def write(file):
    rows = list(results())
    with file.open("w", newline="") as out:
        writer = csv.DictWriter(out, fieldnames=rows[0], lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow(
                {
                    k: f"{v:.6f}" if isinstance(v, (float, np.floating)) else v
                    for k, v in row.items()
                }
            )


if __name__ == "__main__":
    write(ROOT / "summary.csv")
