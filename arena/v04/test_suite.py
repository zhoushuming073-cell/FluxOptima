import csv
from pathlib import Path
import pytest

ROOT = Path(__file__).parent


def test_panel_counts_and_rows():
    for name, n in [("holdout",360),("diagnostic",320),("trials",1680),("masked",60)]:
        with (ROOT/f"{name}.csv").open() as f:
            data = list(csv.DictReader(f))
        assert len(data) == n
        assert len({(r["case"], r.get("tier"), r["seed"], r["mode"]) for r in data}) == n
        assert all(int(r["peak"]) <= 80 for r in data)
        if name == "diagnostic":
            for r in data:
                if r["mode"] in ("prior","current"):
                    assert int(r["probes"]) == sum(int(r[k]) for k in
                            ("accepted","rejected_probes","pending_probes"))


def test_frozen_checks():
    pytest.importorskip("adaptive_concurrency")
    pytest.importorskip("numpy")
    from . import report, diagnostic, holdout
    h,d = report.tables()
    checks = report.gates(report.effects(h,d))
    assert len(checks) == 11 and all(r["passed"] for r in checks)
    for mode in ("current","prior"):
        for row in diagnostic.run_pair(6500,mode):
            assert d[row["case"],1.,6500,mode] == {k:str(v) for k,v in row.items()}
        key = ("writer", 1., 6100, mode)
        assert h[key] == {k:str(v) for k,v in holdout.run_one(key).items()}
