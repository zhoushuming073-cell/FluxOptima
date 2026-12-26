import csv
from pathlib import Path
from statistics import median

import pytest

ROOT = Path(__file__).parent


def test_published_grid():
    data = list(csv.DictReader((ROOT/"trials.csv").read_text().splitlines()))
    grid = {(r["tier"], r["case"], r["mode"], r["seed"]): r for r in data}
    assert len(data) == len(grid) == 1008
    summaries = list(csv.DictReader((ROOT/"summary.csv").read_text().splitlines()))
    assert len(summaries) == 168
    for row in summaries:
        t, case, mode = row["tier"], row["case"], row["mode"]
        ratios = []
        for seed in map(str, range(720, 726)):
            a, b = grid[t, case, "flux", seed], grid[t, case, mode, seed]
            assert a["rows"] == b["rows"] and int(b["peak"]) <= 80
            ratios.append(float(a["seconds"]) / float(b["seconds"]))
        assert float(row["flux_saves_pct"]) == pytest.approx(100*(1-median(ratios)), abs=1e-6)


def test_public_default_replay():
    pytest.importorskip("adaptive_concurrency")
    from .run import trial
    rows = list(csv.DictReader((ROOT/"trials.csv").read_text().splitlines()))
    for mode in ("flux", "adaptive"):
        result = trial((1., "congestion", 720, mode))
        assert {k: str(v) for k, v in result.items()} in rows
