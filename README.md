<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

<p align="center">
  <a href="BENCHMARK.md"><strong>中文</strong></a> &nbsp; · &nbsp;
  <a href="#benchmark-results">Results</a> &nbsp; · &nbsp;
  <a href="#quickstart">Quickstart</a> &nbsp; · &nbsp;
  <a href="#reproduce-the-benchmark">Reproduce</a> &nbsp; · &nbsp;
  <a href="arena/results/trials.csv">Raw data</a> &nbsp; · &nbsp;
  <a href="LICENSE">MIT</a>
</p>

**FluxOptima** is a self-tuning Python scheduler for paginated downloads. Give it a queue of pages and a request budget. It tries new concurrency limits on real work, measures successful pages, saved rows and latency, and rolls back changes that don't pay off.

**Python 3.10+** · **No runtime dependencies** · **Experimental v0.1.0**

## Benchmark results

**First of seven under simulated backend congestion.** FluxOptima finished 12,000 pages in **522 seconds**, saving 7.5% against the runner-up and 20.0% against Netflix Gradient2. Across eight scenarios it took first outright once, tied for first once and finished behind the leader six times.

![Shared congestion. FluxOptima completed the batch in 522.0 s, followed by adaptive-concurrency at 564.2 s and Netflix Gradient2 at 651.8 s.](arena/results/congestion.png)

**One profile, 560 runs.** We tested the same concurrency-only profile against six controllers from five projects. It starts at 32 in-flight requests, keeps eight independent pools active and tunes the global limit between 16 and 80. The default library scheduler also tests pool counts. Use the [benchmark runner](arena/run.py) to reproduce the profile shown here.

### Where it wins

The shared backend gets slower once it has more than 36 requests in flight. In this simulation, FluxOptima averaged **42.3** in flight, compared with **78.7** for Botocore adaptive. The backend never returned HTTP 429, so Botocore's extra throttling never activated. This is where the **61.1%** peak saving comes from.

There was a cost to finishing first. The runner-up, adaptive-concurrency, delivered a lower request P95 of **1.70 s** versus **4.21 s** for FluxOptima. The chart ranks total batch time.

### All eight scenarios

Against adaptive-concurrency, FluxOptima recorded **6 wins, 1 tie and 1 loss**, saving **20.1%** across the suite. Its largest gain against that controller came on the slow API, where median batch time fell from **1,115.5 s to 594.3 s**. With no congestion penalty, four other controllers finished that same workload in under 495 seconds.

![Paired percentage of batch time saved across all 48 matchups. FluxOptima beat all six peers under congestion and tied all six on the fast API.](docs/assets/peer-matrix.svg)

| External controller | Best scenario for FluxOptima | Peak saving | All eight | W / T / L |
|:--|:--|--:|--:|:--:|
| [adaptive-concurrency](https://github.com/aarajh/adaptive-concurrency) | Slow API | **46.7%** | **+20.1%** | 6 / 1 / 1 |
| [Botocore adaptive](https://github.com/boto/botocore) | Congestion | **61.1%** | **+4.7%** | 1 / 1 / 6 |
| [Scrapy AutoThrottle](https://github.com/scrapy/scrapy) | Congestion | 21.4% | −0.7% | 1 / 1 / 6 |
| [AdaptivePID](https://github.com/subratsahu3/adaptive-pid) | Congestion | 24.5% | −2.1% | 2 / 1 / 5 |
| [Netflix AIMD](https://github.com/Netflix/concurrency-limits) | Congestion | 23.6% | −2.4% | 2 / 1 / 5 |
| [Netflix Gradient2](https://github.com/Netflix/concurrency-limits) | Congestion | 20.0% | −3.6% | 1 / 1 / 6 |

Positive numbers mean FluxOptima finished sooner. **Peak** selects the best observed scenario separately for each peer. **All eight** weights scenarios equally using the geometric mean of paired time ratios. Results within ±1% count as ties before rounding.

<details>
<summary><strong>All 56 batch times in seconds</strong></summary>

Each cell is the median of ten simulated runs. Bold marks the lowest median before rounding. The raw data also records rows per minute, P95, 429 responses and in-flight counts.

| Scenario | FluxOptima | adaptive-concurrency | Gradient2 | AIMD | AdaptivePID | Scrapy | Botocore |
|---|---:|---:|---:|---:|---:|---:|---:|
| Fast API | **469.58** | **469.58** | **469.58** | **469.58** | **469.58** | **469.58** | **469.58** |
| Slow API | 594.27 | 1,115.52 | 494.38 | 494.29 | 492.99 | 575.03 | **491.73** |
| Latency shift | 580.84 | 672.97 | 524.50 | 506.81 | **506.41** | 541.06 | 506.46 |
| Congestion | **522.02** | 564.18 | 651.79 | 682.10 | 691.37 | 663.36 | 1,341.80 |
| Mixed pools | 561.74 | 580.58 | 543.24 | 543.52 | 547.70 | 555.70 | **539.33** |
| HTTP 429 | 518.41 | 747.49 | 482.85 | 482.73 | 482.45 | **481.95** | 482.01 |
| Outage | 569.18 | 988.79 | 513.03 | 512.62 | 511.18 | 516.22 | **509.49** |
| Slow writer | 1,046.06 | 1,036.45 | 1,035.02 | 1,124.96 | 1,136.34 | **1,033.98** | **1,033.98** |

[560 individual runs](arena/results/trials.csv) · [56 summaries and 95% intervals](arena/results/summary.csv) · [Peer scores](arena/results/scores.csv)

</details>

<details>
<summary><strong>How the six external controllers were connected</strong></summary>

All seven policies shared the same dispatch, quota and retry code. The experiment measures decisions in virtual time. CPU time, JVM overhead, network stacks, physical storage and other end-to-end framework costs are outside the model.

| Controller | Version and settings |
|---|---|
| FluxOptima | [ConcurrencyOnly](simulation/run.py#L61-L64), selected using seeds 0–9 before this run. Pool-count probes stay off throughout the batch. |
| adaptive-concurrency | 0.1.1, upstream `Controller.observe` with the dispatch-time setting. One page per request, so batch size stays at 1. |
| Netflix Gradient2 and AIMD | `concurrency-limits-core` 0.5.4. Both Java controllers receive dispatch-time in-flight counts, timing in nanoseconds and 429 as a drop. AIMD keeps its 5 s timeout. |
| AdaptivePID | [5fc06f4](https://github.com/subratsahu3/adaptive-pid/tree/5fc06f4d1a02adbf5b7c737d8da8967daad62b8e), 4,000 ms target RTT and upstream PID gains. |
| Scrapy AutoThrottle | 2.20.0, per-pool `_adjust_delay` targeting 8 in flight. Initial delay 60/192 s, bounds 0–60 s, no extra random delay. |
| Botocore adaptive | 1.45.8, one `ClientRateLimiter` per pool with CUBIC, rate tracking and a virtual-clock token bucket. 429 activates throttling. |

Concurrency controllers start at 32 with limits of 16–80. Scrapy and Botocore adjust request pacing and use the shared ceiling of 80. Each controller’s tuning parameters stayed fixed across scenarios. A batch-time contest gives no credit for meeting a latency target or protecting a service.

[Adapter source](arena/run.py) · [Dependency versions](arena/requirements.txt) · [External artifacts and checksums](arena/assets.py)

</details>

<details>
<summary><strong>Workloads, pairing and uncertainty</strong></summary>

**7 policies × 8 scenarios × 10 new seeds = 560 runs.** Seeds 100–109 generate matched queues of 12,000 pages with 500, 2,000, 3,500 or 5,000 rows per page and independent latency multipliers from 0.85 to 1.15. The service models were also used during profile selection. The new seeds test different queues within those models.

Each pool permits 200 requests per rolling minute. The dispatcher targets 192, including retries, and allows up to 10 outstanding requests per pool. Every run starts cold. The timer includes warm-up, probes, waiting, retries and the last simulated write. Checks cover page uniqueness, total rows, quotas and outstanding requests.

| Scenario | Simulated behavior |
|---|---|
| Fast / slow API | Base response time of 1 s or 3 s. |
| Latency shift | 1 s → 3.5 s at 180 s → 1 s at 420 s. |
| Congestion | Base seconds = `1.5 + 0.004 × max(0, in_flight − 36)²`. This curve favors limiting concurrency. |
| Mixed pools | Two randomly selected pools take 6 s, the other six take 1 s. |
| HTTP 429 | Two pools reject new requests from 210 s until 255 s and supply a retry delay. |
| Outage | Responses due between 210 s and 250 s are held until 250 s. Connections survive. |
| Slow writer | One FIFO writer commits 32,000 rows/s and holds each slot until the write completes. |

The final three scenarios use a 2 s base response time. For each peer and seed, divide FluxOptima time by peer time. The scenario saving is 100 × (1 − median ratio) percent. This can differ from dividing the two displayed medians. The 95% intervals resample paired seeds 5,000 times. They cover scenario-level variation, with no adjustment for multiple comparisons or selecting the largest gain.

[Service model](simulation/api.py) · [Scoring code](arena/report.py) · [Full technical report in Chinese](arena/README.md)

</details>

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

This short example exercises dispatch. Longer batches give the controller time to tune. With six to eight pools, the default scheduler can also compare pool counts while holding the global concurrency ceiling steady.

<details>
<summary><strong>Callback contract, quotas and recovery</strong></summary>

- Each limit represents requests per minute for one independently authorized quota pool. Use one pool for credentials that share a quota. Respect provider rules and any aggregate caps.
- Replace the callback with one bounded request and a durable write. The callback receives a job and a zero-based group index. It returns the count of rows saved. Set network timeouts in your client.
- Raise `fluxoptima.Throttled(retry_after=seconds)` on a rate-limit response. The affected pool cools down. The job may run on another eligible pool after the delay. Retries default to two. Other exceptions propagate after outstanding workers drain.
- Submit independent jobs that are valid on every eligible pool. Keep pagination cursors, data validation, and checkpointing in the adapter. The scheduler assumes one request per callback.
- Use `Scheduler(limits, database="tuning.sqlite3")` for a dedicated local tuning history. Reuse the same scheduler instance across batches. Quota windows are in memory and have no cross-process coordination. Allow a full quota window and any outstanding provider cooldown to expire before restarting.
- Inspect `scheduler.status` after a run or enable the `fluxoptima` logger at INFO. Current decision messages are in Chinese.

</details>

## Reproduce the benchmark

The experiment uses **Python 3.12 and Java 21**. Only setup requires internet access. No API keys or market data are needed.

```sh
git clone https://github.com/zhoushuming073-cell/FluxOptima.git
cd FluxOptima
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r arena/requirements.txt 'pytest>=8'
python -m arena.assets
python -m arena.run --workers 4
python -m arena.report
python -m pytest -q
```

To inspect the published run without downloading Java artifacts or running new trials, install the Python benchmark dependencies and run `python -m arena.report`. The worker count controls how many independent simulations run at once.

[MIT license](LICENSE) · [Technical report](arena/README.md) · [Trial data](arena/results/trials.csv) · [Tests](arena/test_arena.py)
