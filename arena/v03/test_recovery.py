from pathlib import Path
import csv

import pytest


def test_cardinality_and_matching():
    root = Path(__file__).parent
    for file, n in [("trials", 1680), ("stress", 720), ("reference", 240)]:
        with (root/f"{file}.csv").open() as f:
            rows = list(csv.DictReader(f))
        assert len(rows) == n
        assert len({(r.get("tier"), r["case"], r["mode"], r["seed"]) for r in rows}) == n
        assert max(int(r["peak"]) for r in rows) <= 80
        for seed in {r["seed"] for r in rows}:
            assert len({r["rows"] for r in rows if r["seed"] == seed}) == 1


def test_original_pressure_is_indistinguishable_before_withdrawal():
    pytest.importorskip("adaptive_concurrency")
    from .stress import service
    for t in [0, 45, 89.999]:
        for load in [32, 40, 80]:
            assert service("relief", t, load) == service("busy", t, load)
    assert service("relief", 90, 40) < service("busy", 90, 40)


def test_replay_and_gates():
    pytest.importorskip("adaptive_concurrency")
    pytest.importorskip("numpy")
    from . import report, run, stress
    from .reference import trial as reference
    grid = report.suite.load(run.ROOT, run.SEEDS)
    data = report.panel()
    for case in stress.CASES:
        for mode in ("current", "prior", "refresh"):
            key = case, 4200, mode
            assert data[key] == {k: str(v) for k,v in stress.run_case(*key).items()}
    key = 1., "congestion", 3101, "flux"
    assert grid[key] == {k: str(v) for k,v in run.trial(key).items()}
    with (run.ROOT/"reference.csv").open() as f:
        assert {k: str(v) for k,v in reference(key[:3]).items()} in list(csv.DictReader(f))
    assert report.gates(data, grid)
