# FluxOptima

**Which is faster, six active quota pools or eight?** On one paginated workload, six pools delivered 20% more rows per minute at a concurrency limit of 32. In a later run at 56, seven delivered the most rows and eight completed the most pages.

FluxOptima is an experimental Python scheduler for bulk API downloads. It tests how many independent quota pools to use and how many requests to keep in flight. Probes run on real queued work. If a candidate fails to improve throughput consistently, the controller returns to its previous settings.

**Python 3.10+** · **MIT** · **Zero runtime dependencies** · [中文说明与实测](BENCHMARK.md)

## Try it offline

```sh
git clone https://github.com/zhoushuming073-cell/FluxOptima.git
cd FluxOptima
python3 replay.py
```

The replay reads two frozen sets of aggregate measurements. It selects six pools at 32 concurrent requests and keeps eight at 56. No network calls, credentials or market data are needed after checkout.

## Offline API benchmark

**800 simulated runs · 10 policies · 8 scenarios · 10 paired seeds.** Each policy downloads the same 12,000 pages per seed with the same quota, retry and dispatch rules. Lower batch time is better. Outlined cells mark the lowest median completion time in each scenario.

![Simulated change in batch time versus fixed 32, by policy and scenario](simulation/results/comparison.png)

Full tuning beat fixed 32 in five scenarios and took longer than concurrency-only tuning in seven. On the slow API, full tuning cut time by 38.5% versus fixed 32 but took 16.8% longer than tuning concurrency alone. In the shared congestion model, the simplified Vegas rule was fastest. **No scenario had full tuning in first place.**

The benchmark runs the original FluxOptima controller and the `adaptive-concurrency==0.1.1` controller with one page per request. AIMD and Vegas are simplified rules. All policies share a virtual transport. This comparison measures scheduling decisions under explicit assumptions, excluding real network and runtime overhead.

[Methods and paired intervals (中文)](simulation/README.md) · [Raw trials](simulation/results/trials.csv) · [Summary](simulation/results/summary.csv)

```sh
# From the repository root in a fresh Python 3.12 virtual environment
python -m pip install -r simulation/requirements.txt
python -m simulation.run --workers 4
python -m simulation.report
```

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

## Field measurements

![Historical ingestion rates and two pool-count comparisons](benchmark.png)

The dynamic period published 5.37× as many rows per minute as an earlier single-pool period. That comparison includes additional quota and other engineering changes. Against a similar-duration fixed eight-pool period, published throughput was **2.4% lower**. The workload and network varied between periods. These results describe the original service and do not establish a speedup for the standalone library.

[Methods and limitations](BENCHMARK.md) · [Window data](windows.csv) · [Phase data](phases.csv)

## Development

```sh
python3 -m pip install '.[test]'
python3 -m pytest -q
```

Tests use synthetic calls and aggregate statistics. They cover selection, rollback, cooldown, restart, rolling quotas, and both recorded decisions.

[MIT License](LICENSE)
