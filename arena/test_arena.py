"""Quick checks for the peer benchmark. Optional assets are loaded offline."""
import csv
from pathlib import Path
from statistics import median

import pytest

ROOT = Path(__file__).parent


def test_release_table():
    if not (ROOT / "results/trials.csv").is_file():
        pytest.skip("no release dataset")
    with (ROOT / "results/trials.csv").open() as f:
        trials = list(csv.DictReader(f))
    assert len(trials) == 560
    by_id = {(r["case"], r["mode"], int(r["seed"])): r for r in trials}
    assert len(by_id) == 560
    with (ROOT / "results/summary.csv").open() as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == 56
    for r in rows:
        savings = []
        for seed in range(100, 110):
            a, b = (by_id[r["case"], m, seed] for m in ("flux", r["mode"]))
            assert a["rows"] == b["rows"] and int(b["pages"]) == 12000
            savings.append(100*(1-float(a["seconds"])/float(b["seconds"])))
        assert float(r["flux_saves_pct"]) == pytest.approx(median(savings), abs=1e-6)


def test_profile_matches_original():
    pytest.importorskip("adaptive_concurrency")
    from .run import Match, Runner
    assert Match("slow", 105, 6000, "flux").run() == Runner("slow", 105, 6000, "concurrency").run()


def test_external_controllers():
    for name in ("adaptive_concurrency", "botocore", "jpype", "scrapy"):
        pytest.importorskip(name)
    if not (ROOT / "_cache/core.jar").exists():
        pytest.skip("run python -m arena.assets first")
    from .run import Match, NAMES
    for mode in NAMES:
        experiment = Match("throttle", 102, 6500, mode)
        data = experiment.run()
        assert data["rejected"] > 0 and data["peak"] <= 80
        if mode == "aws":
            assert sum(c._enabled for c in experiment.policy.clients) == 2
        if mode == "scrapy":
            assert all(s.delay > 0 for s in experiment.policy.slots)
