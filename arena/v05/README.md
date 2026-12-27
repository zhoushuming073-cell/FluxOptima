# FluxOptima v0.5.0 · Live download benchmark

[English overview](../../README.md) · [中文首页](../../BENCHMARK.md) · [Round totals](rounds.csv) · [Verification](verify.py) · [Chart source](chart.py)

**FluxOptima v0.5.0 with feedback ranked 2 of 8 at 2.902 million rows/min** across 4 matched rounds of live Alpaca SIP one-minute bar downloads. Its throughput change was **+4.04% versus Netflix Gradient2** (2/4 rounds won) and **+5.38% versus fixed concurrency 32**.

Each controller independently downloaded 3,026,050 rows across 808 intervals. Each round sampled two intervals for each of 101 tickers in the year-end 2025 Nasdaq-100, one from 2016–2020 and one from 2021–2025.

The leading controller, adaptive-concurrency, processed 3.115 million rows/min. FluxOptima trailed it by 6.81% and lost all four pairings. The exploratory 95% paired bootstrap interval for the throughput change versus Gradient2 was -1.75% to +13.40%. Four rounds are too few to establish a consistent advantage.

![Matched download throughput, elapsed seconds and failed attempts](comparison.svg)

## Results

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

**Network sensitivity.** Across 6,510 attempts, 46 failed and were retried successfully. The server returned 0 HTTP 429 responses. Asterisks mark batches with a non-direct route state. The main ranking retains every matched round. Restricting the comparison to rounds with direct routing and zero failures for all eight controllers (rounds 2 and 4) gives +7.01% versus Gradient2 and +11.11% versus fixed 32. The comparison with Scrapy changes from +75.40% overall to −3.96% in this subset.

## Paired comparisons

Positive percentages mean FluxOptima downloaded more rows per minute. A win means it finished the same work in less time. The last column applies the same filter to **all eight** controllers, keeping only rounds in which all eight recorded direct routing and zero failed attempts.

| Reference | Throughput change | Wins | 95% interval | Direct subset |
|---|---:|---:|---:|---:|
| adaptive-concurrency | -6.81% | 0/4 | -12.11% to -1.07% | -8.49% |
| Netflix Gradient2 | +4.04% | 2/4 | -1.75% to +13.40% | +7.01% |
| Fixed 32 | +5.38% | 3/4 | -4.09% to +14.43% | +11.11% |
| AdaptivePID | +8.32% | 2/4 | -3.59% to +24.46% | -3.59% |
| Netflix AIMD | +45.72% | 3/4 | -0.89% to +126.34% | +2.23% |
| Scrapy AutoThrottle | +75.40% | 2/4 | -9.21% to +232.49% | -3.96% |
| Botocore adaptive | +86.79% | 4/4 | +8.86% to +232.95% | +11.59% |

For each controller, throughput equals 60 times total rows divided by summed batch seconds. Equal output sizes in each pair let us compute the relative throughput as `100 × (sum(peer seconds) / sum(FluxOptima seconds) − 1)`. Changing the denominator to peer seconds would instead measure time saved.

The exploratory 95% intervals use the 2.5th and 97.5th percentiles of 3,000 whole-round bootstrap resamples with replacement, using seed 57301. Four pairs give very few distinct samples. Network conditions can persist across batches, and seven comparisons share the same reference. These intervals describe the observed sample and provide no guarantee about other workloads.

## Workload and order

- **Sample.** The last index snapshot on or before December 31, 2025 was December 22. It contained 101 Nasdaq-100 tickers, counting GOOG and GOOGL separately. This fixed end-of-year universe introduces survivorship bias for earlier years.
- **Requests.** Each controller fetched Alpaca SIP `1Min` bars with raw adjustment, ascending timestamps, `asof=2025-12-31` and a page limit of 10,000. Each request covered up to ten consecutive trading sessions within a calendar year, from 04:00 on the first date through 19:59 on the last in New York time. We retained all returned bars. Every successful job fit in one page.
- **Sampling.** The plan excluded intervals from the prior benchmark cleanup manifest. It sampled one interval per ticker from 2016–2020 and one from 2021–2025 per round, without replacement. Seed 5052026 fixed the shuffle. The workload covers a sample of the decade.
- **Execution.** One process ran the eight controllers sequentially on each new list of 202 ordered jobs. Round two reversed the first order. Round three moved the first four entries to the end, then round four reversed that order. Each controller averaged position 4.5. This balances average position but leaves some controllers exposed to the same network disturbance. The cap was 30 minutes or four rounds, whichever came first.
- **Quota.** Each batch initialized a new controller and HTTP connection pools. The harness carried rolling dispatch histories and cooldowns across batches. Eight independently budgeted pools each had a nominal 200 requests/minute, a working cap of 192 per rolling minute and at most ten outstanding jobs. The upper bound was 80 simultaneous jobs overall. All retries counted.
- **Persistence.** Each run fetched its own data. The adapter checked symbols, date bounds, required fields and written row counts. It compressed each shard with Zstandard level 3, called `fsync` on the temporary file and renamed it atomically. After timing stopped, the harness hashed each ordered job key and its Parquet SHA-256 into a round digest. It checked the job set, rows and digests across controllers before removing temporary market data. Agreement establishes identical output within the round, not data-provider completeness.

## Implementations

The [v0.5.0 source](https://github.com/zhoushuming073-cell/FluxOptima/tree/c9dc675c04786981542c329ab3a1dd35ccc3ee36) ran on macOS arm64 with Python 3.12.16, Requests 2.34.2, orjson 3.13.0, PyArrow 27.0.0 and Java 21 via JPype 1.8.1. The [controller adapters](../run.py) and [baseline wrapper](../../simulation/run.py) supplied scheduling decisions to a common dispatcher. The experiment measures the integrated configurations, including wrapper overhead. It does not benchmark entire crawler or cloud SDK stacks.

| Controller | Code and settings |
|---|---|
| FluxOptima v0.5.0 | `Scheduler([200] * 8, feedback=Feedback(), retries=6)` with `fast=True`, `finish=True`, `pools=False` |
| Fixed 32 | Same dispatcher, constant limit of 32 |
| [adaptive-concurrency](https://github.com/aarajh/adaptive-concurrency/tree/263a28b8ffaceb2044436efdfbb6c84d664c8e32) | 0.1.1, 32 initial workers, range 16–80, batch size 1 |
| [Netflix Gradient2 and AIMD](https://github.com/Netflix/concurrency-limits/tree/39c74f7ef47fb48cd605be98870b51896f4b2fae) | Two Java controllers from concurrency-limits-core 0.5.4, initial limit 32, range 16–80 |
| [AdaptivePID](https://github.com/subratsahu3/adaptive-pid/tree/5fc06f4d1a02adbf5b7c737d8da8967daad62b8e) | Commit `5fc06f4`, target RTT 4,000 ms, limits 16–80 |
| [Scrapy AutoThrottle](https://github.com/scrapy/scrapy/tree/4a421e451845ac0b3047402e43dc285a37ca7664) | 2.20.0, one delay per pool, target concurrency 8 per pool, delay range 0–60 s |
| [Botocore adaptive](https://github.com/boto/botocore/tree/93adfcc4416bbc214dd719b54710844bd8b16394) | 1.45.8, one adaptive client rate limiter per pool, nonblocking token checks |

All configurations allowed six retries per job. The common HTTP layer tried a direct connection first and could fall back to the system route. Transient network and selected HTTP errors triggered a cooldown of at least four seconds. The adapters represent a failed attempt as a drop or throttle signal where supported. The HTTP 429 column counts only actual server responses with that code. A slow connection can still affect measurements even without a route change.

## Reading the data

- `round`, `position`, `mode` identify the batch and its order. `jobs` and `rows` count completed intervals and saved bars.
- `seconds` covers dispatch through the last write, including pacing and retries. It excludes controller setup, post-run hashing and cleanup. `final_s` measures time from the 200th completion through the end of the 202-job batch.
- `requests` counts attempts. `failures` includes failed attempts followed by successful retries. `http429` is a subset of failures. `route_change` flags any observed route state other than direct.
- `p95_s` and `p99_s` use nearest-rank quantiles of successful attempt durations from submission to collection, including queueing, processing and writes. The overview reports the median of the batch P95 values. The local dashboard pools successful attempts, so its P95 can differ.

## Tests

From the repository root on main, verify the round totals and regenerate the SVG using only the Python standard library.

```sh
python3 arena/v05/verify.py
python3 arena/v05/chart.py
```

The public files support offline recalculation. They omit the private HTTP adapter, credentials, security-level request manifest and market data, so they cannot replay the original live requests or verify the deleted files independently.

To test the library and the external adapters, use Python 3.12 and Java 21. Dependency setup downloads the pinned packages and [checksum-verified artifacts](../assets.py). Tests need no market-data credentials.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r arena/requirements.txt 'pytest>=8'
python -m arena.assets
python -m pytest -q -rs test_*.py simulation arena
```

## Archives

[Earlier four-controller field test](../../docs/feedback-v05.md#earlier-four-controller-experiment) · [v0.4 simulations](../v04/README.md) · [v0.3](../v03/README.md) · [v0.2](../v02/README.md) · [v0.1](../README.md)
