"""Cross-check the release tables without downloading data or loading peer packages."""
import csv
import gzip
import hashlib
from collections import defaultdict

from .report import ROOT, load, scores, write


def test_frozen_matrix(tmp_path):
    for line in (ROOT / 'freeze.sha256').read_text().splitlines():
        expected, name = line.split()
        assert hashlib.sha256((ROOT.parents[1] / name).read_bytes()).hexdigest() == expected
    raw = ROOT / "trials.csv.gz"
    data = load(raw)
    assert len(data) == 378
    result = list(scores(data))
    write(tmp_path, result)
    for file in ("summary.csv", "scenarios.csv"):
        assert (ROOT / file).read_bytes() == (tmp_path / file).read_bytes()
    for row in result[:14]:
        assert row["retries"] == 348
        for file in ("README.md", "BENCHMARK.md"):
            body = (ROOT.parents[1] / file).read_text(encoding="utf8")
            assert (f"| {row['index']:.2f} | {row['active']:.2f} | {row['p95_s']:.2f} |") in body
            if row['mode'] != 'pool':
                assert (f"{row['pool_saved_pct']:+.2f}% [{row['lo']:.2f}, {row['hi']:.2f}]"
                        f" | {row['pool_speed_pct']:+.2f}% | {row['pool_w']}/{row['ties']}/{row['pool_l']}") in body


def test_live():
    pairs = defaultdict(list)
    with (ROOT / 'live.csv').open() as src:
        for row in csv.DictReader(src):
            assert int(row["attempts"]) == int(row["jobs"]) + int(row["retries"])
            pairs[row["series"], row["round"]].append(row)
    assert len(pairs) == 16
    for (series, i), rows in pairs.items():
        assert [r["position"] for r in rows] == ["1", "2"]
        assert rows[0]["rows"] == rows[1]["rows"] and rows[0]["jobs"] == rows[1]["jobs"]
        assert all(r["digest_match"] == "1" for r in rows)
        if series == 'dev4peer':
            p, a = sorted(rows, key=lambda r: r["mode"], reverse=True)
            pt, at = float(p["seconds"]), float(a["seconds"])
            for file in ("README.md", "BENCHMARK.md"):
                assert (f"| {pt:.3f} | {at:.3f} | {100*(1-pt/at):+.2f}% | "
                        f"{p['retries']} / {a['retries']} |") in (ROOT.parents[1] / file).read_text(encoding="utf8")
    for name, count in (("dev4", 1134), ("dev4peer", 378)):
        with gzip.open(ROOT / 'archive' / (name + '.csv.gz'), 'rt') as src:
            archive = list(csv.DictReader(src))
            assert len(archive) == count
            for r in archive:
                assert abs(1-float(r["T"])/float(r["base"])-float(r["save"])) < 1e-10
