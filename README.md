<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

<p align="center">
  <a href="BENCHMARK.md"><strong>中文</strong></a> ·
  <a href="#benchmark-results">Benchmarks</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="arena/v02/README.md">Methods</a> ·
  <a href="arena/v02/trials.csv">Raw data</a> ·
  <a href="LICENSE">MIT</a>
</p>

**FluxOptima v0.2.0** tunes concurrency for paginated downloads. Supply a fetch function and the request budget for each independent quota pool. FluxOptima estimates how many requests should be in flight, probes higher limits and backs off when extra work builds a queue.

**Python 3.10+** · **Standard library only** · **Experimental**

## Benchmark results

**3.83% to 25.76% less batch time across the full suite** against six external controllers from five projects. We ran the public default on a simulated API, with 12,000 pages per batch, eight scenarios, three service-time multipliers and six paired seeds. All **1,008** runs passed the completion, duplicate and quota checks.

![Suite savings and the effect of removing congestion](arena/v02/overview.png)

**The strongest result comes from a shared backend that slows down under load.** At 1.0×, FluxOptima finished in 479.1 s against 563.1 s for the runner-up, adaptive-concurrency. The paired saving was 14.84%. The runner-up used fewer active requests (32.0 vs 40.2) and achieved a lower P95 (1.70 vs 1.86 s).

**The ranking changes on lighter workloads.** At 0.7×, five controllers edged ahead by less than 1% in aggregate. Removing the three congestion settings puts Gradient2 and Botocore ahead overall. Against Botocore, just two large wins outweigh ten losses.

| Controller | 0.7× | 1.0× | 1.4× | All 24 | Without congestion | W / T / L |
|---|---:|---:|---:|---:|---:|---:|
| adaptive-concurrency | +13.73% | +25.72% | +36.14% | **+25.76%** | +27.74% | 19 / 5 / 0 |
| Netflix Gradient2 | -0.47% | +3.70% | +8.09% | **+3.83%** | -0.27% | 4 / 17 / 3 |
| Netflix AIMD | -0.63% | +4.82% | +11.83% | **+5.48%** | +1.43% | 6 / 13 / 5 |
| AdaptivePID | -0.61% | +5.19% | +23.09% | **+9.81%** | +6.22% | 8 / 10 / 6 |
| Scrapy AutoThrottle | -0.22% | +6.39% | +12.68% | **+6.43%** | +3.03% | 10 / 12 / 2 |
| Botocore adaptive | -0.97% | +11.44% | +11.63% | **+7.55%** | -1.00% | 2 / 12 / 10 |

Positive numbers mean less time for FluxOptima. Each setting uses the median paired time ratio. Aggregates give every setting equal weight via the geometric mean of ratios. A tie means within ±1%. Scrapy and Botocore regulate request timing. All controllers share the same dispatcher. These comparisons cover control decisions in virtual time, excluding framework overhead and real network I/O.

<details>
<summary><strong>All 144 head-to-head comparisons</strong></summary>

![Per-setting paired savings for all six peers](arena/v02/matrix.png)

</details>

### Throughput and cost

| Controller | Batch s ↓ | M rows/min ↑ | P95 s ↓ | Mean in flight ↓ | Peak | Total 429s |
|---|---:|---:|---:|---:|---:|---:|
| FluxOptima | 583.1 | 3.636 | 3.47 | 45.89 | 80 | 36 |
| adaptive-concurrency | 805.1 | 2.780 | 3.07 | 28.88 | 37 | 36 |
| Netflix Gradient2 | 616.6 | 3.538 | 4.31 | 49.98 | 80 | 36 |
| Netflix AIMD | 633.7 | 3.502 | 4.30 | 45.80 | 80 | 36 |
| AdaptivePID | 687.0 | 3.414 | 4.26 | 43.64 | 80 | 36 |
| Scrapy AutoThrottle | 631.1 | 3.439 | 4.23 | 46.97 | 80 | 36 |
| Botocore adaptive | 667.1 | 3.477 | 4.53 | 53.50 | 80 | 36 |

The first four columns after the name average the 24 setting medians. P95 is computed per run on successful requests. Peak and HTTP 429 totals cover all 144 runs per controller. In-flight work is a resource proxy. CPU time, memory and energy were not measured.

[Per-setting data and 95% intervals](arena/v02/summary.csv) · [Aggregate intervals](arena/v02/scores.csv) · [Versions, scenarios and limitations](arena/v02/README.md)

## What changed

The default checks completed requests every second. After a cap change it waits for fresh observations spanning at least four seconds. It uses per-pool median service times, quota rates and completed pages per second to size the next probe. A dead band limits needless changes. When latency rises without sufficient capacity or throughput gains, the controller rolls back and pauses further increases.

All configured pools remain eligible, subject to their cooldowns. Each batch starts with four slots per pool, up to ten per pool. For migrations, `classic=True` retains the earlier tuning behavior. The default starts fresh even when a database is supplied.

A separate [held-out study](https://github.com/zhoushuming073-cell/FluxOptima/tree/390bb87c3832d7be1f503dad0df0fe37c9f552ad/research/feedback) tested feedback delay, sensor count and a DEA frontier filter. The main substitution test missed its threshold. The released controller uses observable request events and has no fitted model or DEA dependency.

## Quickstart

Install from a local checkout with `python3 -m pip install .`, or copy [fluxoptima.py](fluxoptima.py) into your project.

```python
from fluxoptima import Scheduler

def fetch(page, group):
    # Replace with one bounded request and an idempotent write.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200] * 8) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

Each callback must be thread-safe, perform one bounded request, save the page idempotently and return a nonnegative integer row count. Supply timeouts in your client. Raise `fluxoptima.Throttled(retry_after=seconds)` for a rate limit. The affected pool cools down. The job can retry on any eligible pool after the delay, up to twice by default. Other exceptions propagate after workers drain.

Use 1–8 independently authorized pools. Group credentials sharing a quota together and respect aggregate provider limits. Reuse one scheduler instance across batches. Rolling windows and cooldowns live in memory and do not coordinate across processes or restarts. Keep pagination state, validation and checkpoints in the adapter. An optional dedicated `database="tuning.sqlite3"` stores the latest decision snapshot, available as `scheduler.status`.

## Reproduce the benchmark

From the repository root, use Python 3.12 and Java 21. Setup downloads pinned assets with checksum verification. The simulation runs offline without API keys.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r arena/requirements.txt 'pytest>=8'
python -m arena.assets
python -m arena.v02.run --workers 2
python -m arena.v02.report
python -m pytest -q
```

To redraw both charts from checked-in data, install the benchmark requirements and run `python -m arena.v02.report`. The library has no benchmark dependencies at runtime.
