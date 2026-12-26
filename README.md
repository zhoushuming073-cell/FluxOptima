# FluxOptima

**Stop guessing how many workers you need.**

FluxOptima is an experimental Python scheduler for bulk API downloads. It runs probes on queued pages, measures throughput and latency, and rolls back changes that fail to improve performance.

**Python 3.10+** · **MIT** · **Zero runtime dependencies** · [中文说明与实测](BENCHMARK.md)

## Fastest of seven under simulated backend congestion

**522 seconds for 12,000 pages.** In this selected scenario, FluxOptima took **7.5% less time** than the runner-up, adaptive-concurrency, and **20.0% less** than Netflix Gradient2.

![Median batch time under simulated congestion for FluxOptima and six external controllers](arena/results/congestion.png)

The same FluxOptima profile competed in every run. It kept all eight quota pools active and tuned concurrency alone. The default library configuration also probes pool counts. All controllers shared a simulated transport and quota budget. The comparison covers controller decisions, not end-to-end framework performance.

Across **560 runs**, FluxOptima led outright in one scenario, tied for first in one and trailed the fastest controller in six. The highlighted scenario penalizes high concurrency. At 4.21 s, FluxOptima's median run-level P95 exceeded the runner-up's 1.70 s.

[All eight scenarios and methods](arena/README.md) · [Reproduce the benchmark](arena/README.md#复现) · [Raw trials](arena/results/trials.csv) · [Summary](arena/results/summary.csv)

## Try it offline

```sh
git clone https://github.com/zhoushuming073-cell/FluxOptima.git
cd FluxOptima
python3 replay.py
```

The replay reads two frozen sets of aggregate measurements. It selects six pools at 32 concurrent requests and keeps eight at 56. No network calls, credentials or market data are needed after checkout.

## Run your own jobs

```python
from fluxoptima import Scheduler

def fetch(page, group):
    # Stand-in for a thread-safe client and an idempotent page writer.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200] * 8) as scheduler:
    written = scheduler.run(range(16), fetch)
    print(written)  # 800
```

Install locally with `python3 -m pip install .` or use the single module directly. The small example exercises dispatch. Longer batches provide enough samples for tuning.

- Each limit represents requests per minute for one independently authorized quota pool. Use one pool for credentials that share a quota. Respect provider rules and any aggregate caps.
- Replace the callback with one bounded request and a durable write. The callback receives a job and a zero-based group index. It returns the count of rows saved. Set network timeouts in your client.
- Raise `fluxoptima.Throttled(retry_after=seconds)` on a rate-limit response. The affected pool cools down. The job may run on another eligible pool after the delay. Retries default to two. Other exceptions propagate after outstanding workers drain.
- Submit independent jobs that are valid on every eligible pool. Keep pagination cursors, data validation, and checkpointing in the adapter. The scheduler assumes one request per callback.
- Use `Scheduler(limits, database="tuning.sqlite3")` for a dedicated local tuning history. Reuse the same scheduler instance across batches. Quota windows are in memory and have no cross-process coordination. Allow a full quota window and any outstanding provider cooldown to expire before restarting.
- Inspect `scheduler.status` after a run or enable the `fluxoptima` logger at INFO. Current decision messages are in Chinese.

## How it decides

1. **Pace each pool.** Spread requests across a rolling minute and target 96% of the configured limit, with a minimum of one request per minute. A pool has at most ten outstanding calls.
2. **Compare pool counts.** With six to eight pools, test eligible subsets in two passes. Hold the global concurrency ceiling steady. Each probe allows eight seconds to settle and at least twenty seconds to measure. The score blends successful pages and useful rows, with guardrails on latency and data density.
3. **Probe concurrency separately.** Try a neighboring ceiling, compare throughput and tail latency, and back off after unsuccessful probes. Keep only confirmed settings for restart. The default search range is 16–80, subject to the per-pool cap.

This first release extracts the controller from a market-data ingestion service and adds a portable callback runner. It supports one to eight pools and is calibrated for long batches with many successful pages. Small workloads can finish before a probe completes. The runner leaves transport, application storage, network routing, and system services to the caller.

## Further evidence

[Historical ingestion measurements](BENCHMARK.md#生产服务历史观测) cover the original market-data service. [Earlier selection experiments](simulation/README.md) use a separate seed set. The results above come from the new controller comparison.

## Development

```sh
python3 -m pip install '.[test]'
python3 -m pytest -q
```

Tests use synthetic calls and aggregate statistics. They cover selection, rollback, cooldown, restart, rolling quotas, and both recorded decisions.

[MIT License](LICENSE)
