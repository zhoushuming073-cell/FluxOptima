# FluxOptima v0.6.0 · How to read the scores

[English results](../../README.md#simulation) · [中文结果](../../BENCHMARK.md#模拟横评) · [Protocol](PLAN.md) · [Input hashes](freeze.sha256)

## Evidence

| File | Contents |
|---|---|
| [trials.csv.gz](trials.csv.gz) | 5,292 scored virtual batches, one row per model, scene, job count, seed and configuration |
| [summary.csv](summary.csv) | Rankings overall, by family and by batch size |
| [scenarios.csv](scenarios.csv) | Every scenario, both pooled across sizes and split by size |
| [live.csv](live.csv) | 32 historical real download batches in four separate studies, including both sides of every pair |

The two models were used during development. The six scored seeds were fresh. The [protocol](PLAN.md) and [code inputs](freeze.sha256) were fixed locally before the run and published together with the results. This is an internal benchmark. A second full run in the same environment reproduced the uncompressed CSV byte for byte. Its SHA-256 is `1c83484a597ada9d0c62ee6f61ffedfaad56958293cda5287f3e7087d531a2c9`.

![PoolFeedback time saved against adaptive-concurrency by size and scenario](comparison.svg)

[Scorecard source](chart.py) · Cells below 0.005% in magnitude display as approximately zero.

## Replay

The report uses only the Python standard library. It checks the matrix, matched row counts, positive timings, retry counts, occupancy and per-pool limits. Run these commands at the repository root.

```sh
python3 -m arena.v06.report --out /tmp/flux-scores
diff arena/v06/summary.csv /tmp/flux-scores/summary.csv
diff arena/v06/scenarios.csv /tmp/flux-scores/scenarios.csv
```

The [archived scheduler](archive/fluxoptima.py) preserves the original v0.6.0 module hash. To run this historical simulation with the correct imports, check out tag `v0.6.0` in a separate worktree first.

For the simulation, use a separate environment with Python 3.12 and Java 21 on the path. The recorded environment used Python 3.12.16 on macOS arm64. The setup step fetches the pinned Java and PID artifacts and verifies their hashes. Review [the artifact list](../assets.py) before running external code. After setup, the simulator runs offline. Use a fresh path for each output.

```sh
python3 -m pip install -r arena/requirements.txt numpy==2.5.5 pytest
python3 -m arena.assets
export JAVA_TOOL_OPTIONS=-Xrs
python3 -m arena.v06.run --workers 5 --output /tmp/flux-rerun.csv
python3 -m arena.v06.report /tmp/flux-rerun.csv --out /tmp/flux-rerun
python3 -m pytest -q test_*.py simulation arena
```

## Comparison design

Each of 21 scenarios uses the same synthetic page order and exogenous draws across policies at 200, 2,000 and 10,000 jobs for seeds 81001 through 81006. The [driver](run.py) runs the actual dispatcher with a virtual clock, executor and event queue. Virtual time excludes the computation cost of the controller, runtime scheduling, real TLS and filesystem overhead. Each retry consumes quota. Assertions check completions, duplicate writes, total rows, pacing, cooldowns, attempt counts and occupancy. One integration pass of 84 runs at seed 81000 is excluded from scores.

- **Wire** includes setup, latency changes, noise, congestion, recovery, throttling and a serialized writer. Width above a scenario-dependent threshold can incur a convex delay. The writer scene inherits a factor of two on propagation including setup, with the unscaled setup supplied as telemetry. Fault injects one 429 on each selected page and requests 1.5 s of cooldown. Warm and drift use an unscored precursor of up to 800 jobs, a 65 s gap and up to 40 warm connections. Controllers start afresh except where a policy supports explicit transfer.
- **FIFO** uses propagation followed by three shared queues for transfer, CPU and disk. There is no explicit width penalty. High limits can hide propagation delay at the expense of queueing. Warm starts with 40 reusable connections. See [workloads.py](workloads.py) for the distributions. Neither model is calibrated to predict an Alpaca download.
- **Policies** share eight virtual pools paced at 192 starts per rolling minute out of a nominal 200, ten slots per pool. Six [external controller adapters](../run.py) use [these versions and settings](../v05/README.md#implementations), including adaptive-concurrency 0.1.1, Netflix Gradient2 and AIMD 0.5.4, AdaptivePID at 5fc06f4, Scrapy 2.20.0 and Botocore 1.45.8. Scrapy and Botocore govern per-pool delays. These are comparisons of adapted control rules. The benchmark does not run entire cloud SDKs or crawler stacks.
- **Other modes** are fixed 32 and 64, a local [Vegas-style heuristic](../../simulation/run.py) and five v0.6.0 choices. The latter use `PoolFeedback()`, no feedback option, `Feedback()`, `Feedback(cost_aware=True)` and `BudgetFeedback(economize=True)`. The last one receives a matching environment label for eligible history. No policy gets future service times or scenario labels.

## Scoring

Time index = 100 × exp(weighted mean of log(T_row / T_fixed32)). Each model family gets half the weight and all scenarios within a family share its weight equally. Sizes and seeds count equally. Subtables renormalize to included cells. Lower indices win. Pool ranked second in Wire and sixth in FIFO. Its balance across both families gave it the lowest combined index. Different workload weights can change the winner.

Time saved = mean of 100 × (1 − T_pool / T_row). Throughput change = mean of 100 × (T_row / T_pool − 1). These are arithmetic means of paired percentages. They cannot be read directly from differences in the geometric index. Positive favors Pool. Active is busy request-seconds divided by elapsed seconds. P95 is the nearest-rank successful latency in each batch. Mean seconds, active and P95 use the same weights. W/T/L and retry counts are raw counts, with ties within 1 ns. The self comparison records 378 ties.

The 95% interval on time saved resamples all six seeds with replacement 5,000 times, using the same draw across cells and policies (seed 81299). Six seeds give limited precision. These descriptive intervals omit model uncertainty and multiple-comparison corrections. Against adaptive-concurrency the overall 5.70% saving clears the stated 1% practical threshold with a positive lower bound. The 200-job estimate of 0.86% falls short. No scenario-size mean loss exceeded 5%, though individual runs did. Relative to Feedback the 0.56% saving also falls short.

## Live evidence

The primary historical comparison, `dev4peer`, used the exact released module with PoolFeedback and adaptive-concurrency 0.1.1 through the earlier classic dispatcher. Both used the same I/O adapter. Each side independently fetched 14,400 five-session jobs drawn from 2016–2025 using the year-end 2025 Nasdaq-100 universe (101 symbols, survivorship bias). The sample used raw SIP minute bars. Both sides started each batch cold and carried quota history across batches. Position records execution order. Parsing, compression, retries and synchronous writes were timed. Ordered file digests and row counts were compared afterward. The public data contain aggregate measurements only.

| Paired subset | Pool seconds | Peer seconds | Pool time saved | In-flight change |
|---|---:|---:|---:|---:|
| 200 jobs × 2 | 18.7753 | 18.0997 | −3.733% | −5.47% |
| 2,000 jobs × 2 | 168.4160 | 169.1309 | +0.423% | +6.74% |
| All direct, zero retries | 187.1913 | 187.2306 | +0.021% | +5.49% |
| 10,000 jobs × 1 | 456.2797 | 452.7762 | −0.774% | +29.36% |
| All five | 643.4710 | 640.0068 | −0.541% | +21.39% |

Here time saved uses summed elapsed seconds and in-flight changes use time-weighted occupancy. The short pairs reused the task list with reversed order. The second arm always won those four pairs. The primary 10,000-job pair experienced route changes and 31 versus 19 retries. No clean primary pair remains. These results cannot isolate the algorithm or establish a live win.

In [live.csv](live.csv), `dev4` compares Pool against dev3. The `dev3` and `dev2` series compare previous candidates against adaptive-concurrency. Empty average occupancy means unavailable. No pooling across studies. The [earlier three-way live test](archive/early-live.csv) counted 24 complete matched rounds and excluded one unmatched batch. That earlier candidate lost to both peers. [v0.5.0 live results](../v05/README.md) remain separate.

Earlier simulations are also available as [dev4 versus dev3, v0.5 and fixed 32](archive/dev4.csv.gz) and [dev4 versus adaptive-concurrency](archive/dev4peer.csv.gz). Each reference has 378 comparisons. In these historical files, base and T are reference and dev4 seconds, save and gain are fractional time savings and throughput changes, and active, p95 and drain are fractional changes relative to the reference. They use earlier seeds and are excluded from the release ranking.
