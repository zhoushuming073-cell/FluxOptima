# FluxOptima v0.7.0 simulation records

[English](../../README.md#benchmarks) · [中文](../../BENCHMARK.md#版本对比) · [Scores](summary.csv) · [Configuration search](tuning.csv) · [Module digests](sources.json)

Both studies use the same v0.7.0 scheduler module, identified as `dev6` in the CSV files. The v0.6.0 module is [archived](../v06/archive/fluxoptima.py). The library default is unchanged. All FluxOptima version comparisons here explicitly enable PoolFeedback.

## Results by version

The entries show the percentage of batch time saved against v0.6.0. The composite averages three groups equally. Shifts are separate. Changes count actual changes of the concurrency cap per batch, including reversals.

| Policy | Composite | Ordinary | Extreme | Stress controls | Shifts | Changes |
|---|---:|---:|---:|---:|---:|---:|
| v0.6.0 | — | — | — | — | — | 2.34 |
| dev1 | +13.78% | -0.79% | +37.65% | -2.00% | +10.53% | 4.54 |
| dev2 | +7.87% | +0.05% | +20.96% | +1.03% | +1.39% | 3.05 |
| dev3 | +15.19% | -0.52% | +40.23% | -1.51% | +8.13% | 2.36 |
| dev4 | +19.91% | -0.20% | +49.31% | -1.14% | +9.21% | 1.80 |
| dev5 | +20.93% | -2.07% | +52.28% | -1.47% | +12.85% | 0.76 |
| dev6 / v0.7.0 | +20.92% | -1.65% | +51.64% | -0.59% | +12.97% | 0.65 |

The difference between dev6 and dev5 was −0.014% (95% seed interval −0.49% to +0.47%). The largest gains over v0.6 came from limiting early queue growth. In the extreme group, each request incurs an extra 0.009 or 0.014 seconds times the square of the number of in-flight requests above 14, 18 or 22. These thresholds and the group weights are modeling choices. Ordinary networks include cold replay, simulated SIP and direct timing replay. The ten stress controls cover slow service, throttling, queueing, noise, writing, congestion and four FIFO models. Four shift cases cover queue onset, clearing, service slowdown and recovery.

## How to read the data

- [Version trials](versions.csv.gz) contain 23 scenarios × 2 sizes × 24 seeds (127001–127024) × 7 schedulers, for 7,728 batches. Every version ran the same batch inputs at 200 and 2,000 jobs. The selection of workloads follows the dev6 study. No parameters were refit for this comparison.
- [Peer trials](peers.csv.gz) contain 23 scenarios × 2 sizes × 12 seeds (125001–125012) × 22 configurations, for 12,144 batches. These include 12 adaptive-concurrency 0.1.1 configurations, three FluxOptima versions and seven diagnostics. The two files have separate seeds and must be scored separately.
- The driver uses a virtual clock with eight independent quota pools. Each pool allows up to ten in-flight jobs and 192 starts per rolling minute. Retries count. The score script checks matched output row counts, attempts, retries and recorded maxima. The CSVs contain summary measurements per simulated batch. They exclude raw API responses and private connection traces.
- Each comparison uses 100 × (1 − geometric mean of paired elapsed-time ratios). Groups receive equal weight, then scenarios, sizes and seeds within groups receive equal weight. The change, P95 and occupancy summaries use arithmetic averages with the same weights. P95 and occupancy are relative changes against the reference. The interval resamples entire seeds jointly 5,000 times. It covers seed variation within these models only. It does not measure production uncertainty or adjust for repeated model development.

## Peer selection

Both final grids had 48 settings. Earlier development effort differed. Selection used seeds 122001–122006. The peer grid varied initial workers over 16, 18, 20, 22, 24, 26, 28, 30, 32, 34, 36, 40, 44, 48, 56 and 64, and worker_probe_min_ratio over 1.00, 1.05 and 1.13. The tuning table reports time saved against dev5. The peer used the upstream Controller with per-job observations and the same quota driver. FluxOptima used one configuration across all scenarios. Its search varied starting cap, slowdown threshold, dispersion threshold and shrink exponent. The selected values were 23, 2.1, 2.3 and 0.4.

| Reference | Initial workers | Probe threshold | v0.7.0 time saved |
|---|---:|---:|---:|
| Single configuration across three groups | 26 | 1.00 | +9.09% |
| Ordinary specialist | 64 | 1.00 | −1.89% |
| Extreme specialist | 16 | 1.05 | −2.24% |
| Stress specialist | 40 | 1.00 | −0.70% |
| Specialists combined with equal group weights | varies | varies | −1.61% |
| Shift specialist, scored separately | 28 | 1.05 | +1.60% |

The combined specialist comparison gives the peer the group label in advance. Its 95% interval for FluxOptima time saved was −2.53% to −0.80%. The corresponding single-configuration interval was +8.58% to +9.66%. The shift interval crossed zero.

An initial evaluation exposed a harmful expansion becoming the rollback target of a later reduction. Expansion verification was added before the final peer evaluation on fresh seeds. The numerical settings were unchanged. The peer file includes the earlier rule as unverified, plus equal_start (dev5 at 23), start22, no_check (skip reduction verification), no_refresh, one_wave and no_cut.

## Offline verification

Run from the repository root with Python 3.12 and NumPy 2.5.5. The library itself has no NumPy dependency.

```sh
python3 -m arena.v07.report
git diff --exit-code -- arena/v07/summary.csv
```

This recomputes scores from the published trials. Recreating the synthetic job streams from scratch also requires local historical timing samples and development snapshots that are outside the repository. Virtual elapsed times exclude real network variation, scheduling overhead and disk I/O. The earlier [live comparisons](../v06/README.md#live-evidence) used different schedulers.
