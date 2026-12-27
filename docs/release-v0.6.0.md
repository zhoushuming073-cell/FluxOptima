# FluxOptima v0.6.0

Opt in with `Scheduler(limits=[200], feedback=PoolFeedback())`. The default policy is unchanged. PoolFeedback estimates demand by pool, limits exploration when little work remains and rolls back unproductive changes. The release adds connection timing through PageResult, per-job Retryable delays and optional cost-aware and budget-aware policies.

[All simulation results](../arena/v06/README.md) cover 14 configurations in 5,292 matched runs. PoolFeedback ranked first overall. Against adaptive-concurrency it saved 5.70% on average while using 16.91% more in-flight requests. It placed fourth at 200 jobs.

[Live Alpaca results](../arena/v06/live.csv) show no clear lead. Each side won two of the four direct, retry-free pairs. Including the 10,000-job pair with route changes and retries, PoolFeedback took 0.541% longer.

Python 3.10+ · Standard library at runtime · MIT
