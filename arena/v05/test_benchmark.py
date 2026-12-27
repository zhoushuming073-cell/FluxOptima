"""Check the published comparison without external packages or API access."""

import csv
from pathlib import Path
import runpy
from statistics import median

import pytest

ROOT = Path(__file__).resolve().parent
verify = runpy.run_path(str(ROOT / "verify.py"))


def test_published_totals():
    groups = verify["load"]()
    ranks = verify["summary"](groups)
    assert len(ranks) == 8
    for r in ranks:
        mode = r["mode"]
        assert sum(g[mode]["jobs"] for g in groups) == 808
        gain, wins, bounds = verify["effects"](groups, mode)
        ours = next(x for x in ranks if x["mode"] == "v05")
        assert gain == pytest.approx((ours["rpm"] / r["rpm"] - 1) * 100)
        assert 0 <= wins <= 4 and bounds[0] <= gain <= bounds[1]
        p95 = median(g[mode]["p95_s"] for g in groups)
        for name, scale, digits in [("README.md", 1e6, 3), ("BENCHMARK.md", 1e4, 2)]:
            body = (ROOT.parents[1] / name).read_text(encoding="utf-8").replace("**", "")
            expected = (f"| {r['name']} | {r['rpm'] / scale:.{digits}f} | "
                        f"{r['seconds']:.2f} | {p95:.3f} | {r['failures']} |")
            assert expected in body


@pytest.mark.parametrize("field,value", [
    ("rows", "1"), ("seconds", "nan"), ("requests", "0"), ("position", "0"), ("mode", "unknown")
])
def test_invalid_batch(tmp_path, field, value):
    with (ROOT / "rounds.csv").open(encoding="utf-8") as source:
        data = list(csv.DictReader(source))
    data[0][field] = value
    with (tmp_path / "rounds.csv").open("w", encoding="utf-8", newline="") as target:
        writer = csv.DictWriter(target, fieldnames=list(data[0]))
        writer.writeheader()
        writer.writerows(data)
    with pytest.raises(ValueError):
        verify["load"](tmp_path)
