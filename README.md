<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

<p align="center">
  <a href="BENCHMARK.md"><strong>中文</strong></a> ·
  <a href="#benchmark-results">Benchmarks</a> ·
  <a href="#quickstart">Quickstart</a> ·
  <a href="docs/feedback-v05.md">Methods</a> ·
  <a href="docs/v05-rounds.csv">Paired timings</a> ·
  <a href="LICENSE">MIT</a>
</p>

# FluxOptima v0.5.0

FluxOptima schedules concurrent page downloads across independent API quotas. You provide the fetch function and a request budget for each pool. The scheduler decides when to start each request and how much work to keep in flight.

**Python 3.10+** · **Standard library only** · **MIT**

### What's new

Pass `feedback=Feedback()` to try the new latency-aware scheduler. If a few slow requests tie up workers while most responses stay fast, the scheduler can temporarily admit more work. When delays spread, it can lower the limit. Near the end of a batch it prefers responsive pools with fewer outstanding requests.

Existing calls keep the v0.4 policy. The new policy preserves the quota checks and sends no speculative duplicates. [Configuration and diagnostics](docs/feedback-v05.md)

## Quickstart

Install from a local checkout with `python3 -m pip install .`, or copy [fluxoptima.py](fluxoptima.py) into your project.

```python
from fluxoptima import Feedback, Scheduler

def fetch(page, group):
    # Replace with one bounded request and an idempotent write.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200] * 8, feedback=Feedback()) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

Each callback must be thread-safe, perform one bounded request, save the page idempotently and return a nonnegative integer row count. Supply timeouts in your client. Raise `fluxoptima.Throttled(retry_after=seconds)` for a rate limit. The affected pool cools down. The job can retry on any eligible pool after the delay, up to twice by default. Other exceptions propagate after workers drain.

Use 1–8 independently authorized pools. Group credentials sharing a quota together and respect aggregate provider limits. Reuse one scheduler instance across batches. Rolling windows and cooldowns live in memory and do not coordinate across processes or restarts. Keep pagination state, validation and checkpoints in the adapter. An optional dedicated `database="tuning.sqlite3"` stores the latest decision snapshot, available as `scheduler.status`.

See `scheduler.status["last_check"]` for the most recent optional probe decision and `scheduler.status["deferred"]` for deferral counts. A positive estimated payoff is a heuristic. The scheduler never sends extra synthetic requests.

## Benchmark results

In eight matched rounds of real minute-bar downloads, the opt-in policy processed **16.09% more rows per minute than v0.4** and **9.21% more than Netflix Gradient2**. It won six of eight rounds against each. Gradient2 had a lower P99 latency.

| Controller | Million rows/min ↑ | P95 (s) ↓ | P99 (s) ↓ | Mean final 1% (s) ↓ |
|---|---:|---:|---:|---:|
| FluxOptima 0.5 with feedback | **2.783** | **6.910** | 12.398 | **1.332** |
| Netflix Gradient2 | 2.548 | 7.371 | **10.829** | 1.783 |
| FluxOptima 0.4 | 2.397 | 9.372 | 15.029 | 2.114 |
| Fixed concurrency 32 | 1.786 | 11.408 | 22.634 | 3.166 |

**How to interpret this run.** Each controller wrote 12,167,420 rows across 3,232 intervals. Network errors ended the ninth round early, so the table includes only the eight rounds with identical outputs. The 95% paired bootstrap intervals for throughput change include zero against both v0.4 (−1.28% to +35.05%) and Gradient2 (−1.06% to +19.80%). These observations do not establish a consistent advantage across networks.

[Experiment design and limitations](docs/feedback-v05.md#field-test) · [Per-round timings](docs/v05-rounds.csv) · [Recompute the comparisons](docs/verify_v05.py)

## Earlier benchmarks · v0.4 simulations

**38.98% lower P95 request latency under slow writes.** Across 60 paired simulations against the previous default, v0.4 used 31.85% fewer in-flight requests on average and took 0.16% longer to finish the batch. P95 improved in 59 of 60 pairs. These are simulated results for one bottleneck, with three service-time multipliers.

When a shared writer is already busy, extra workers can spend their time waiting in its queue. FluxOptima now checks whether the batch has enough work left to benefit from a trial. It also looks for persistent latency and a link between page size and completion gaps. A change in those signals lets it resume tuning without waiting out a fixed pause.

### What happens when the writer recovers?

![Median batch times and P95 for seven controllers in two matched environments](arena/v04/writer.png)

All seven controllers were run on 20 fresh seeds in each setting. The first 90 seconds matched exactly for each controller and seed. When the writer sped up, FluxOptima finished in 248.40 s against Botocore's 244.38 s. FluxOptima's median P95 was 3.03 s against Botocore's 7.09 s. Against the previous default, its page rate in seconds 100–180 rose 9.12%.

**Where the rule falls short.** In a separate replay hiding page sizes from the controller, the P95 reduction shrank to 11.64%. Skipping late probes in short batches also increased completion time slightly. [Held-out comparisons](arena/v04/effects.csv) · [Masked outputs](arena/v04/mask_effects.csv) · [Frozen criteria](https://github.com/zhoushuming073-cell/FluxOptima/blob/01799d76652d5af627e23117b13c723ca6636589/research/probe_value/PROTOCOL.md)

### Standard benchmark

Across 24 equally weighted settings, FluxOptima took **3.77% to 25.21% less batch time** than each of the six external controllers. Removing backend congestion puts Gradient2 and Botocore ahead. Against the previous default the overall time change was +0.007%.

![Effect of removing congestion](arena/v04/overview.png)

| Controller | 0.7× | 1.0× | 1.4× | All 24 | Without congestion | W / T / L |
|---|---:|---:|---:|---:|---:|---:|
| adaptive-concurrency | +13.40% | +24.52% | +36.00% | **+25.21%** | +27.17% | 19 / 5 / 0 |
| Netflix Gradient2 | -0.51% | +3.65% | +8.00% | **+3.77%** | -0.31% | 4 / 16 / 4 |
| Netflix AIMD | -0.67% | +4.89% | +11.75% | **+5.46%** | +1.40% | 6 / 13 / 5 |
| AdaptivePID | -0.66% | +5.11% | +23.01% | **+9.74%** | +6.17% | 8 / 10 / 6 |
| Scrapy AutoThrottle | -0.28% | +6.43% | +12.54% | **+6.38%** | +2.96% | 10 / 11 / 3 |
| Botocore adaptive | -1.02% | +11.41% | +11.53% | **+7.49%** | -1.05% | 2 / 11 / 11 |

The fixed panel contains 1,680 runs. We ran the default on all 240 workloads and reused 1,440 matched external records, verifying 12 by replay. The new writer tests above ran all six peers from scratch. Each comparison uses the median of paired time ratios and their geometric mean across settings. Positive savings favor FluxOptima. A tie is within ±1%. The common dispatcher uses virtual time and excludes the controllers' CPU overhead. These are comparisons of control decisions under fixed configurations.

<details>
<summary><strong>All 144 head-to-head comparisons and resource use</strong></summary>

![Per-setting batch savings](arena/v04/matrix.png)

| Controller | Batch s ↓ | M rows/min ↑ | P95 s ↓ | Mean in flight | Peak | Total 429s |
|---|---:|---:|---:|---:|---:|---:|
| FluxOptima | 583.6 | 3.625 | 3.19 | 44.02 | 80 | 60 |
| adaptive-concurrency | 799.0 | 2.790 | 3.07 | 29.06 | 37 | 60 |
| Netflix Gradient2 | 616.3 | 3.528 | 4.30 | 49.96 | 80 | 60 |
| Netflix AIMD | 633.6 | 3.492 | 4.30 | 45.80 | 80 | 60 |
| AdaptivePID | 686.7 | 3.405 | 4.26 | 43.63 | 80 | 60 |
| Scrapy AutoThrottle | 630.8 | 3.431 | 4.23 | 46.98 | 80 | 60 |
| Botocore adaptive | 666.8 | 3.468 | 4.53 | 53.51 | 80 | 60 |

The first four numeric columns average 24 setting medians. Peak and HTTP 429 totals cover all 240 standard runs per controller. In-flight requests are a proxy for occupied slots. No CPU, memory or energy claims are implied.

</details>

[All methods and results](arena/v04/README.md) · [Raw fixed panel](arena/v04/trials.csv) · [Writer runs](arena/v04/diagnostic.csv) · [Paired comparisons](arena/v04/holdout.csv)

## Reproduce the v0.4 simulations

Run from the project root with Python 3.12 and Java 21. Setup requires internet access. Simulation uses no credentials.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r arena/requirements.txt 'pytest>=8'
python -m arena.assets
python -m arena.v04.run --workers 3
python -m arena.v04.holdout --workers 3
python -m arena.v04.diagnostic --workers 3
python -m arena.v04.sensitivity
python -m arena.v04.report
python -m pytest -q
```

Add `--fresh` to the v04.run command to execute the entire external panel. To rebuild charts from published data, install the benchmark requirements and run `python -m arena.v04.report`.
