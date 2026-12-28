<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Self-tuning API downloads">
</p>

[中文](BENCHMARK.md) · [Quickstart](#quickstart) · [Benchmarks](#benchmarks) · [Methods and data](arena/v07/README.md) · [MIT](LICENSE)

# FluxOptima v0.7.0

Schedule independent API requests across one to eight quota pools. Give FluxOptima a job list, a fetch function and each pool’s per-minute budget. The scheduler controls when each request starts, which pool handles it and how many requests can run together.

**Python 3.10+ · Standard library at runtime · [Source at v0.7.0](https://github.com/zhoushuming073-cell/FluxOptima/tree/f969fee982b1c19f9533e32272297511e4b7e63a)**

The optional `PoolFeedback()` policy now starts more conservatively and checks whether changing concurrency helped. The default policy is unchanged. In simulations against v0.6.0, batches finished **51.64% sooner under extreme congestion** and took **1.65% longer on ordinary networks**. The benefit depends on how quickly your service queues requests.

## Quickstart

Install the tested commit with Git and pip, or copy [fluxoptima.py](fluxoptima.py) into your project.

```sh
python3 -m pip install "git+https://github.com/zhoushuming073-cell/FluxOptima.git@f969fee982b1c19f9533e32272297511e4b7e63a"
```

This example runs locally without credentials or network access.

```python
from fluxoptima import PoolFeedback, Scheduler

def fetch(page, pool):
    # Replace with one request using client[pool] and an idempotent write.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200, 200], feedback=PoolFeedback()) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

### What changes with PoolFeedback

With eight pools the shared cap starts at 23 requests, down from 32. When ready work is waiting for a slot, the controller considers both the median request time after connection setup and the spread of those times. It can try one increase and one reduction per batch. It uses subsequent jobs to estimate capacity and can undo each change once. No extra probe requests are sent.

Read `scheduler.status` for `cap`, `reason`, `reference_seconds`, `validating` and `evidence`. A short batch may end before verification. The evidence describes whether a reduction helped estimated capacity. It cannot identify the physical cause of a slowdown.

- Omit `feedback` to keep the previous default. [Feedback](docs/feedback-v05.md) remains available. `Feedback(cost_aware=True)` accounts for setup costs. `BudgetFeedback(economize=True)` can briefly reuse experience across runs on the same scheduler with a matching non-secret `environment` label. PoolFeedback starts fresh each batch.
- Use one entry per independent quota, combine shared limits and enforce any provider-wide cap. Reuse one scheduler. Rolling windows and cooldowns are local to that instance.
- Each thread-safe callback should issue one bounded request using the zero-based pool index, validate and persist the result idempotently, then return a nonnegative row count or `PageResult(rows, connect_seconds)`. Use zero for a reused connection. Handle pagination, timeouts and checkpoints in the adapter.
- Raise `Throttled(retry_after=seconds)` to cool down a rate-limited pool or `Retryable(retry_after=seconds)` to defer one job after a transient transport failure. Every attempt spends quota. Two retries are allowed by default. Read `scheduler.status` for diagnostics.

## Benchmarks

### v0.7.0 vs v0.6.0

Both versions use `PoolFeedback()`. Positive values mean less elapsed time for the same batch. The comparison covers 7,728 simulated batches across seven versions, 23 scenarios, two sizes and 24 paired seeds. The published module matches the tested dev6 source byte for byte.

| Workload | 200 jobs | 2,000 jobs | Both sizes |
|---|---:|---:|---:|
| Three groups, equal weight | +21.06% | +20.79% | +20.92% |
| Ordinary network | -3.01% | -0.31% | -1.65% |
| Extreme congestion | +52.11% | +51.16% | +51.64% |
| Stress controls | +0.28% | -1.47% | -0.59% |
| Excluding extreme congestion | -1.35% | -0.89% | -1.12% |
| Regime shifts (separate) | +5.28% | +20.02% | +12.97% |

The three-group estimate is **+20.92%** (95% seed interval +20.32% to +21.47%). It gives extreme congestion one third of the weight. Removing that group reverses the result. Across the same three groups, average cap changes fell from 2.34 to 0.65 per batch and mean in-flight work fell 15.59%.

### Against adaptive-concurrency 0.1.1

In a separate simulation, v0.7.0 saved **9.09%** against one configuration selected across all three groups. Giving the peer a separately tuned configuration for each group put FluxOptima **1.61% behind** (200 jobs −3.26%, 2,000 jobs +0.02%). Both searches considered 48 configurations. The peer’s group-specific choices require advance knowledge of the workload.

These are virtual-clock experiments. No live speedup has been established for v0.7.0. The archived live comparisons below used earlier versions.

[Methods, limitations and offline verification](arena/v07/README.md) · [Full results](arena/v07/summary.csv) · [Version trials](arena/v07/versions.csv.gz) · [Peer trials](arena/v07/peers.csv.gz)

## Earlier versions

<details>
<summary>v0.6.0 · 14-way simulation and live Alpaca results</summary>

## Simulation

All 14 configurations ran the same 378 batches each, for 5,292 runs across two equally weighted model families, 21 scenarios, three sizes and six fresh seeds. Each of eight independent virtual pools allowed 192 starts per rolling minute and ten concurrent requests. Each configuration retried 348 injected throttles.

The time index sets fixed 32 to 100. Lower is better. The last three columns compare PoolFeedback against each row. Positive changes favor Pool. Brackets show descriptive 95% paired seed bootstrap intervals. P95 averages per-batch successful request percentiles.

| Rank | Configuration | Time index ↓ | In flight | P95 s | Pool time saved [95%] | Pool throughput Δ | W/T/L |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | FluxOptima PoolFeedback | 93.75 | 31.93 | 3.47 | — | — | — |
| 2 | FluxOptima Feedback | 94.46 | 31.92 | 3.48 | +0.56% [0.05, 1.11] | +0.96% | 170/67/141 |
| 3 | FluxOptima Budget (economize) | 95.17 | 30.32 | 3.38 | +1.09% [0.68, 1.71] | +1.98% | 158/80/140 |
| 4 | FluxOptima default | 95.39 | 31.38 | 3.46 | +1.39% [1.00, 1.89] | +2.12% | 172/67/139 |
| 5 | FluxOptima Feedback (cost) | 97.19 | 30.91 | 3.47 | +3.15% [2.65, 3.77] | +4.14% | 211/68/99 |
| 6 | Fixed 32 | 100.00 | 27.09 | 3.26 | +5.48% [5.21, 5.72] | +7.80% | 235/78/65 |
| 7 | adaptive-concurrency | 100.48 | 27.31 | 3.29 | +5.70% [5.22, 6.22] | +8.65% | 220/63/95 |
| 8 | Vegas-style | 101.15 | 27.65 | 3.29 | +6.03% [5.56, 6.52] | +9.91% | 174/70/134 |
| 9 | Netflix Gradient2 | 109.36 | 37.29 | 5.83 | +11.34% [10.96, 11.68] | +22.14% | 230/30/118 |
| 10 | Scrapy AutoThrottle | 113.12 | 46.64 | 7.94 | +11.70% [11.37, 12.04] | +33.43% | 203/42/133 |
| 11 | Netflix AIMD | 113.18 | 39.76 | 7.61 | +12.23% [11.84, 12.62] | +31.92% | 229/15/134 |
| 12 | Fixed 64 | 113.38 | 47.83 | 5.85 | +11.76% [11.41, 12.11] | +33.86% | 193/42/143 |
| 13 | AdaptivePID | 114.59 | 40.24 | 7.66 | +12.58% [12.22, 12.95] | +36.31% | 249/6/123 |
| 14 | Botocore adaptive | 128.60 | 55.65 | 8.77 | +16.66% [16.28, 17.03] | +71.15% | 184/43/151 |

**Batch size changes the result.** Pool ranked fourth at 200 jobs and first at 2,000 and 10,000. It saved 0.86%, 7.16% and 9.09% respectively against adaptive-concurrency. It used 16.91% more in-flight requests on average and raised P95 from 3.29 to 3.47 seconds. Budget won Wire, where Pool placed second. Botocore won FIFO, where Pool placed sixth. Pool lost all six 200-job congestion pairs by 4.66% on average and was 0.023% slower in the simulated SIP scenario.

[Methods and reproduction](arena/v06/README.md) · [Rankings by size and family](arena/v06/summary.csv) · [All scenarios](arena/v06/scenarios.csv) · [All trials](arena/v06/trials.csv.gz)

## Live benchmark

The tested dev4 scheduler module is byte-identical to v0.6.0. These are all matched Alpaca SIP one-minute download pairs against adaptive-concurrency 0.1.1. Timings include retries, parsing, compression and disk writes. Rows and output digests matched within each pair.

| Round | Jobs each | First | Pool s | adaptive s | Pool time saved | Retries Pool / peer |
|---:|---:|---|---:|---:|---:|---:|
| 1 | 200 | Pool | 10.053 | 8.888 | -13.12% | 0 / 0 |
| 2 | 200 | adaptive | 8.722 | 9.212 | +5.32% | 0 / 0 |
| 3 | 2,000 | adaptive | 83.506 | 85.441 | +2.26% | 0 / 0 |
| 4 | 2,000 | Pool | 84.910 | 83.690 | -1.46% | 0 / 0 |
| 5 | 10,000 | Pool | 456.280 | 452.776 | -0.77% | 31 / 19 |

The first four pairs used direct routing with zero retries. Pool took 187.1913 s versus 187.2306 s, saving **0.021%** with 5.49% more in-flight requests. The second arm won every time. Both arms switched routes at 10,000 jobs. Keeping all five pairs gives 643.4710 s versus 640.0068 s, **0.541% slower** for Pool. Neither side received HTTP 429. Order and network effects remain unresolved.

[All live batches and development comparisons](arena/v06/live.csv) · [History and limitations](arena/v06/README.md#live-evidence)

Run `python3 -m arena.v06.report` from the repository root to check the full matrix and recompute ranks offline.

</details>

<details>
<summary>Archived v0.5.0 live comparison · separate from the simulation ranking</summary>

| Controller | Million rows/min ↑ | Total seconds ↓ | Median batch P95 (s) ↓ | Failed attempts |
|---|---:|---:|---:|---:|
| adaptive-concurrency | 3.115 | 58.30 | 4.347 | 0 |
| **FluxOptima v0.5.0** | **2.902** | **62.55** | **4.647** | **0** |
| Netflix Gradient2 | 2.790 | 65.08 | 6.569 | 0 |
| Fixed 32 | 2.754 | 65.92 | 5.950 | 0 |
| AdaptivePID | 2.679 | 67.76 | 8.707 | 25 |
| Netflix AIMD | 1.992 | 91.16 | 7.687 | 2 |
| Scrapy AutoThrottle | 1.655 | 109.72 | 10.464 | 17 |
| Botocore adaptive | 1.554 | 116.84 | 10.968 | 2 |

[FluxOptima v0.5.0](arena/v05/README.md) · [v0.1–v0.4](arena/v05/README.md#archives)

</details>
