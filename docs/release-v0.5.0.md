## FluxOptima 0.5.0

This release adds an opt-in concurrency policy for paginated downloads on Python 3.10+. Existing calls keep the v0.4 behavior. The runtime uses only the Python standard library.

- Enable the new controller with `Scheduler(limits, feedback=Feedback())`.
- Track short and long latency trends, the age of in-flight requests and recent response percentiles.
- Prefer responsive quota pools near the end of a batch. Quota windows and retry cooldowns still apply. No speculative duplicates are sent.
- Inspect `scheduler.status` for the current admission target, late requests and the reason for changing concurrency.

In eight matched download rounds, feedback increased aggregate throughput by 16.09% over v0.4 and 9.21% over Gradient2. Both 95% intervals included zero. Gradient2 recorded lower P99 latency. A network outage interrupted round nine, which was excluded from the comparison.

[Quickstart](https://github.com/zhoushuming073-cell/FluxOptima/blob/v0.5.0/README.md#quickstart) · [中文说明](https://github.com/zhoushuming073-cell/FluxOptima/blob/v0.5.0/BENCHMARK.md) · [Methods](https://github.com/zhoushuming073-cell/FluxOptima/blob/v0.5.0/docs/feedback-v05.md)
