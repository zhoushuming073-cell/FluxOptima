# FluxOptima v0.5.0 feedback policy

Pass `feedback=Feedback()` to enable latency feedback. Omitting it preserves the previous scheduling behavior.

```python
from fluxoptima import Feedback, Scheduler

def download(jobs, fetch, limits):
    with Scheduler(limits, feedback=Feedback()) as scheduler:
        rows = scheduler.run(jobs, fetch)
        return rows, scheduler.status
```

Pass an existing fetch function that returns a nonnegative integer row count. A quota pool needs its own independent request budget. The dispatcher still reserves one quota slot per attempt, including retries. No duplicate speculative requests are issued.

## Controls

- `fast=True` maintains two moving averages using capped samples. The scheduler periodically checks the ages of requests still in flight. When a minority is slow and the median stays stable it can temporarily admit extra work, up to two additional slots per pool in aggregate. Persistent pressure reduces the ceiling. Existing requests finish normally.
- `finish=True` prefers available pools with lower measured latency and fewer outstanding requests near the end of a batch. Consistently slow pools receive at most one outstanding job in that phase. The choice is made only among requests permitted by the quota gates.
- `pools=False` leaves the usual per-pool concurrency allowance unchanged during the main part of a batch. Enabling this experimental switch gives slower, low-error pools extra slots to compensate for latency. Separate tests found inconsistent benefits.
- The original optimizer still estimates demand, checks the value of a probe and rolls back unsuccessful expansions. The fast layer changes admission without modifying the account limits. Passing both `classic=True` and a feedback configuration is invalid.

The status snapshot includes the slow target in `cap`, the admission target in `effective`, the fast decision in `guard`, the count of late requests in `overdue`, four recent latency quantiles in `latency` (50, 90, 95 and 99 percent) and time-based scores in `pool_risk`. The short latency sample is a control signal. Use batch-level request logs for reporting percentiles.

This policy needs workload-specific evaluation. A shared queue or a burst affecting many consecutive requests can make extra concurrency counterproductive. Benchmark independent runs with identical work, separate quota compliance checks and paired output validation.

## Field test

The [v0.5.0 benchmark](../arena/v05/README.md) compares the released policy with six external controllers and a fixed limit of 32. The [per-batch data](../arena/v05/rounds.csv) include execution order, elapsed time, failed attempts and route changes. Run `python3 arena/v05/verify.py` to check the comparisons offline.

## Earlier four-controller experiment

This was a separate development run with longer batches and a different set of controllers. Its timings are kept for historical comparison and excluded from the release benchmark.

Four controllers used the same HTTP transport, persistence code and rolling budgets in a single process. Each round sampled 404 intervals across 101 Nasdaq-100 securities from the end of 2025, covering years from 2016 through 2025. Each controller independently downloaded the same ordered sample of Alpaca SIP one-minute bars. We rotated the order of controllers across rounds and compared the SHA-256 digests of their compressed Parquet outputs. The field test enabled `fast` and `finish` and left `pools` disabled.

The eight complete rounds each passed the output comparison. Every controller started with 32 slots. Each of eight independently budgeted pools allowed up to 192 dispatches per rolling minute and up to ten in-flight requests. The Gradient2 adapter used Netflix concurrency-limits 0.5.4 with a range of 16 to 80. The dispatcher counted retries against the same budgets. No HTTP 429 responses occurred in the eight matched rounds.

The run ended after 24 minutes and 13 seconds of a planned 30 minutes. During the ninth round a network failure exhausted retries. All results from that incomplete round were excluded. Network errors and route changes in earlier complete rounds remain in the comparison. Fixed 32 took 143.61 seconds in round eight, making its aggregate especially sensitive to that round.

We measured from dispatch loop start through durable shard writes. Request latency includes transport, parsing and persistence for successful attempts. The final 1% measures the time from completion number 400 until the end of the 404-job batch. Total throughput divides total rows by total elapsed time. Resampling whole matched rounds 3,000 times gives exploratory percentile intervals. Eight rounds on one machine provide limited evidence about other workloads.

Run `python3 docs/verify_v05.py` from the project root to recompute throughput, tail time, win counts and intervals from [aggregate timings](v05-rounds.csv). The CSV contains no bar values or request credentials. Request-level percentiles come from the original run and cannot be recovered from round aggregates.
