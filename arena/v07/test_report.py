"""Keep the published scores, archive and tagged module aligned."""

import csv
import hashlib
import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent


def test_modules():
    digests = json.loads((ROOT / "sources.json").read_text())
    for mode, path in (
        ("v06", ROOT.parent / "v06/archive/fluxoptima.py"),
        ("dev6", ROOT.parents[1] / "fluxoptima.py"),
    ):
        assert hashlib.sha256(path.read_bytes()).hexdigest() == digests[mode]


def test_tables(tmp_path):
    pytest.importorskip("numpy")
    from .report import write

    file = tmp_path / "summary.csv"
    write(file)
    with file.open() as src, (ROOT / "summary.csv").open() as recorded:
        rows = list(csv.DictReader(src))
        assert rows == list(csv.DictReader(recorded))
    for filename in ("README.md", "BENCHMARK.md"):
        body = (ROOT.parents[1] / filename).read_text()
        assert (
            "FluxOptima v0.7.0" in body
            and "FluxOptima.git@f969fee982b1c19f9533e32272297511e4b7e63a" in body
        )
        for group in (
            "core",
            "ordinary",
            "extreme",
            "guard",
            "without_extreme",
            "shift",
        ):
            values = {
                r["jobs"]: float(r["saved_pct"])
                for r in rows
                if r["mode"] == "dev6"
                and r["reference"] == "v06"
                and r["group"] == group
            }
            assert (
                " | ".join(f"{values[n]:+.2f}%" for n in ("200", "2000", "both"))
                in body
            )
