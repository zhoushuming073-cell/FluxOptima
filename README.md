<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

<p align="center">
  <a href="BENCHMARK.md"><strong>中文</strong></a> ·
  <a href="#benchmark-results">Benchmarks</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="arena/v03/README.md">Methods</a> ·
  <a href="arena/v03/trials.csv">Raw data</a> ·
  <a href="LICENSE">MIT</a>
</p>

**FluxOptima v0.3.0** tunes concurrency for paginated downloads. Supply a fetch function and the request budget for each independent quota pool. FluxOptima estimates how many requests should be in flight, probes higher limits and backs off when extra work builds a queue.

**Python 3.10+** · **Standard library only** · **Experimental**

## Benchmark results

**Within 3.2% of the fastest median in all four recovery tests.** FluxOptima finished first when backend pressure cleared, and within 1% of the leader when it stayed high. On gradually rising latency and small steps, several peers reached the quota ceiling sooner.

![Recovery benchmark across seven controllers](arena/v03/recovery.png)

Each test used 5,000 pages and 20 matched seeds. The largest gap is a descriptive comparison of four simulated settings. [All recovery metrics](arena/v03/stress_summary.csv) · [Paired intervals](arena/v03/effects.csv)

### The standard suite

**3.79% to 25.23% less batch time** across the full suite against six controllers from five projects. The public default ran on the same simulated API as each peer. Eight scenarios × three service-time multipliers × ten paired seeds × seven controllers gave 1,680 runs with 12,000 pages each.

![How removing backend congestion changes the results](arena/v03/overview.png)

The shared backend penalizes excess requests even when it sends no HTTP 429. Removing these three settings puts Gradient2 and Botocore ahead. At 0.7×, five controllers finish faster, by 0.28% to 1.02%.

| Controller | 0.7× | 1.0× | 1.4× | All 24 | Without congestion | W / T / L |
|---|---:|---:|---:|---:|---:|---:|
| adaptive-concurrency | +13.40% | +24.54% | +36.04% | **+25.23%** | +27.20% | 19 / 5 / 0 |
| Netflix Gradient2 | -0.51% | +3.67% | +8.03% | **+3.79%** | -0.29% | 4 / 17 / 3 |
| Netflix AIMD | -0.67% | +4.91% | +11.79% | **+5.49%** | +1.43% | 6 / 13 / 5 |
| AdaptivePID | -0.66% | +5.13% | +23.06% | **+9.77%** | +6.20% | 8 / 10 / 6 |
| Scrapy AutoThrottle | -0.28% | +6.45% | +12.56% | **+6.39%** | +2.98% | 10 / 11 / 3 |
| Botocore adaptive | -1.02% | +11.43% | +11.55% | **+7.50%** | -1.03% | 2 / 11 / 11 |

Positive numbers mean less time for FluxOptima. Each setting uses the median paired time ratio. Aggregates give every setting equal weight via the geometric mean of ratios. A tie means within ±1%. Scrapy and Botocore regulate request timing. All controllers share the same dispatcher. These comparisons cover control decisions in virtual time, excluding framework overhead and real network I/O.

<details>
<summary><strong>All 144 head-to-head comparisons</strong></summary>

![Per-setting paired savings for all six peers](arena/v03/matrix.png)

</details>

### Throughput and cost

| Controller | Batch s ↓ | M rows/min ↑ | P95 s ↓ | Mean in flight ↓ | Peak | Total 429s |
|---|---:|---:|---:|---:|---:|---:|
| FluxOptima | 583.3 | 3.626 | 3.58 | 46.28 | 80 | 60 |
| adaptive-concurrency | 799.0 | 2.790 | 3.07 | 29.06 | 37 | 60 |
| Netflix Gradient2 | 616.3 | 3.528 | 4.30 | 49.96 | 80 | 60 |
| Netflix AIMD | 633.6 | 3.492 | 4.30 | 45.80 | 80 | 60 |
| AdaptivePID | 686.7 | 3.405 | 4.26 | 43.63 | 80 | 60 |
| Scrapy AutoThrottle | 630.8 | 3.431 | 4.23 | 46.98 | 80 | 60 |
| Botocore adaptive | 666.8 | 3.468 | 4.53 | 53.51 | 80 | 60 |

The first four columns after the name average the 24 setting medians. P95 is computed per run on successful requests. Peak and HTTP 429 totals cover all 240 standard runs per controller. In-flight work is a resource proxy. CPU time, memory and energy were not measured.

[Per-setting data and 95% intervals](arena/v03/summary.csv) · [Aggregate intervals](arena/v03/scores.csv) · [Versions, scenarios and limitations](arena/v03/README.md)

## What changed

A stable limit can leave capacity idle. When requests keep filling the available slots while throughput falls below budget, v0.3 briefly tries a higher limit, returns to the original one and estimates what that original limit would have delivered during the trial. It keeps the increase only if the measured gain clears a margin and latency stays within bounds.

**Latency warning.** On the standard suite, batch time changed by just +0.008% against the previous default. When a serial writer limited throughput at 1.0×, request P95 rose **29.88%**. Test on your own workload before upgrading a latency-sensitive pipeline. [All paired changes](arena/v03/regression.csv)

**Trade-off.** In the paired recovery tests, page throughput in seconds 100–180 increased 16.97% over the previous default across drift and small steps. On this measure, FluxOptima was 1.07% behind a simple 30-second reset. Once pressure cleared, FluxOptima delivered 22.90% more pages per second in seconds 100–130 than the reset rule. Persistent pressure raised request P95 by 7.01% against the previous default. [Protocol and model](https://github.com/zhoushuming073-cell/FluxOptima/tree/c04d9748cc8c7c7ff386759a6893a8a1ccdeb4a1/research/escape) · [Technical results](arena/v03/README.md)

All configured pools remain eligible, subject to cooldowns. Each batch starts with four slots per pool and allows up to ten. The new policy uses completed requests and quota state. No extra sensors, trained model or synthetic requests are required. The legacy pool-search policy remains accessible with `classic=True`.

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
python -m arena.v03.run --workers 2
python -m arena.v03.reference
python -m arena.v03.stress --workers 2
python -m arena.v03.report
python -m pytest -q
```

To rebuild all three figures from the checked-in CSV files, install the benchmark requirements and run `python -m arena.v03.report`. Library use requires only the Python standard library.
