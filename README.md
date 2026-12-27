<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Self-tuning API downloads">
</p>

[中文版](BENCHMARK.md) · [Quickstart](#quickstart) · [Live benchmark](#live-benchmark) · [Configuration](docs/feedback-v05.md) · [MIT](LICENSE)

# FluxOptima v0.5.0

FluxOptima schedules independent API requests across one to eight quota pools. Give it a list of jobs, a fetch function and a per-minute budget for each pool. It chooses when to start each request, which pool to use and how many jobs to keep in flight.

**Python 3.10+ · No runtime dependencies · [v0.5.0 release](https://github.com/zhoushuming073-cell/FluxOptima/releases/tag/v0.5.0)**

## Quickstart

Install the tagged release with Git and pip, or copy [fluxoptima.py](fluxoptima.py) into your project.

```sh
python3 -m pip install "git+https://github.com/zhoushuming073-cell/FluxOptima.git@v0.5.0"
```

This example runs locally without credentials or network access.

```python
from fluxoptima import Feedback, Scheduler

def fetch(page, pool):
    # Replace with one request using client[pool] and an idempotent write.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200, 200], feedback=Feedback()) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

### What feedback changes

**Opt in with `feedback=Feedback()`.** If a few slow requests occupy workers while typical latency stays low, the scheduler can let more jobs start. When the slowdown spreads, it can reduce concurrency. Near the end of a batch, it favors responsive pools with less outstanding work. It never issues speculative copies of a job.

| Option | Default in `Feedback()` | Effect |
|---|---|---|
| `fast` | `True` | React to the age of outstanding work between regular tuning decisions |
| `finish` | `True` | Prefer pools likely to finish the remaining requests sooner |
| `pools` | `False` | Experimentally give slower, low-error pools extra slots |

Omit `feedback` to retain the previous default. The `classic=True` option cannot be combined with feedback. [Control logic and diagnostics](docs/feedback-v05.md)

### Using a live API

- **Budgets.** Use one entry in `limits` per independently authorized quota. Combine credentials that share a limit and respect any provider-wide cap. Reuse one scheduler for successive batches. Its rate windows and cooldowns live in memory within that instance.
- **Callbacks.** The pool index starts at zero. Each thread-safe callback should issue one bounded request, save its page idempotently and return a nonnegative integer row count. Your adapter handles timeouts, pagination, validation and checkpoints.
- **Retries.** Raise `fluxoptima.Throttled(retry_after=seconds)` on rate limiting. The pool cools down and a later attempt can use any eligible pool. Each attempt spends quota. The default allows two retries. Other exceptions propagate after workers drain.
- **Monitoring.** Read `scheduler.status` for the latest decision. Use a dedicated `database="tuning.sqlite3"` to retain the snapshot. Save job progress separately.

## Live benchmark

**FluxOptima v0.5.0 with feedback ranked 2 of 8 at 2.902 million rows/min** across 4 matched rounds of live Alpaca SIP one-minute bar downloads. Its throughput change was **+4.04% versus Netflix Gradient2** (2/4 rounds won) and **+5.38% versus fixed concurrency 32**.

Each controller independently downloaded 3,026,050 rows across 808 intervals. Each round sampled two intervals for each of 101 tickers in the year-end 2025 Nasdaq-100, one from 2016–2020 and one from 2021–2025.

The leading controller, adaptive-concurrency, processed 3.115 million rows/min. FluxOptima trailed it by 6.81% and lost all four pairings. The exploratory 95% paired bootstrap interval for the throughput change versus Gradient2 was -1.75% to +13.40%. Four rounds are too few to establish a consistent advantage.

![Throughput, per-round elapsed seconds and failed attempts for all eight controllers](arena/v05/comparison.svg)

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

The test used short, sequential batches on one Mac. Each controller downloaded the same intervals in a given round through a shared adapter design. We timed dispatch through compressed Parquet writes and verified matching output digests before counting a round. The comparison covers these controller configurations on this network. It cannot establish a general speed advantage or predict sustained multi-hour performance.

[Method, versions and paired comparisons](arena/v05/README.md) · [Round timings](arena/v05/rounds.csv) · [Earlier experiments](arena/v05/README.md#archives)

## Check the results

From a checkout of the **main branch**, run the following commands with Python 3.10 or newer. They read the published aggregates offline and make no API calls.

```sh
python3 arena/v05/verify.py
python3 arena/v05/chart.py
```

The tagged library and the benchmark use the same scheduler code. The benchmark files were added after the release. See the [test instructions](arena/v05/README.md#tests) for the separate controller dependencies.
