<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima 自适应 API 下载调度器">
</p>

[English](README.md) · [快速接入](#快速接入) · [真实下载跑分](#真实下载跑分) · [模拟横评](#模拟横评) · [实验方法](arena/v06/README.md) · [MIT](LICENSE)

# FluxOptima v0.6.0

FluxOptima 为批量 API 下载分配并发。你提供任务列表、单次请求函数和每个配额池的每分钟预算，调度器决定何时发出请求、使用哪个池，以及同时保留多少个在途任务。

**Python 3.10 及以上 · 核心库仅用标准库 · [v0.6.0 发布页](https://github.com/zhoushuming073-cell/FluxOptima/releases/tag/v0.6.0)**

**v0.6.0 新增可选的 PoolFeedback。** 它在 14 种配置的模拟横评中综合排名第一，相对 adaptive-concurrency 平均节时 5.70%。真实 Alpaca 直连零重试的四对实验双方各赢两次，合计用时仅差 0.039 秒。现有证据不足以证明线上领先。

## 快速接入

用 Git 和 pip 安装指定版本，也可以直接复制 [fluxoptima.py](fluxoptima.py)。

```sh
python3 -m pip install "git+https://github.com/zhoushuming073-cell/FluxOptima.git@v0.6.0"
```

下面的示例在本地模拟 16 页数据，不需要密钥，也不会联网。

```python
from fluxoptima import PoolFeedback, Scheduler

def fetch(page, pool):
    # 实际使用时，用 client[pool] 请求一页数据并幂等写入。
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200, 200], feedback=PoolFeedback()) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

### 什么时候值得调并发

PoolFeedback 从每池 4 个共享并发名额起步。它在积累两轮成功样本后，以各池请求速率和扣除建连时间后的服务时间估算需求。它给所有池合计预留一份余量。如果剩余任务不足以验证下一次调整，就保持当前上限。若增加并发只让请求变慢，控制器会回退，等服务时间明显变化后再试。收尾时优先选择能更早完成任务的池。

- 省略 `feedback` 保留原默认策略。[Feedback](docs/feedback-v05.md) 仍可用，`Feedback(cost_aware=True)` 考虑建连成本。`BudgetFeedback(economize=True)` 可在同一调度器上通过相同的非敏感 `environment` 标签短期复用经验。PoolFeedback 每批重新估计。
- 每个独立配额填一项，共享额度应合并，并遵守服务商总上限。复用同一个调度器。滚动窗口和冷却保存在实例内，多个进程之间不共享。
- 回调按从零开始的池号发出一次有限时请求，校验并幂等保存后返回非负行数，或返回 `PageResult(rows, connect_seconds)`。复用连接时建连时间填零。分页、超时、断点由调用方处理。
- 遇到限流抛出 `Throttled(retry_after=seconds)` 让该池冷却。临时传输故障可用 `Retryable(retry_after=seconds)` 延后该任务。每次尝试计入配额，默认最多重试两次。可通过 `scheduler.status` 查看状态。

## 模拟横评

每种配置完成同样的 378 个批次，共 5,292 场。两套模拟器等权，覆盖 21 个场景、3 种任务量和 6 个新随机种子。各配置均使用 8 个独立虚拟池，每池每分钟最多派发 192 次，最多同时在途 10 个。每种配置都经历了 348 次预设的限流重试。

时间指数以固定并发 32 为 100，越低越好。右侧三列均从 PoolFeedback 的角度与当行对比，正数代表 Pool 节时或吞吐提高。方括号为按种子配对重采样的描述性 95% 区间。P95 是成功请求的批内 P95 再取加权平均。

| 排名 | 配置 | 时间指数 ↓ | 平均在途 | P95 秒 | Pool 节时及区间 | Pool 吞吐变化 | 胜/平/负 |
|---:|---|---:|---:|---:|---:|---:|---:|
| 1 | FluxOptima PoolFeedback | 93.75 | 31.93 | 3.47 | — | — | — |
| 2 | FluxOptima Feedback | 94.46 | 31.92 | 3.48 | +0.56% [0.05, 1.11] | +0.96% | 170/67/141 |
| 3 | FluxOptima Budget (economize) | 95.17 | 30.32 | 3.38 | +1.09% [0.68, 1.71] | +1.98% | 158/80/140 |
| 4 | FluxOptima default | 95.39 | 31.38 | 3.46 | +1.39% [1.00, 1.89] | +2.12% | 172/67/139 |
| 5 | FluxOptima Feedback (cost) | 97.19 | 30.91 | 3.47 | +3.15% [2.65, 3.77] | +4.14% | 211/68/99 |
| 6 | Fixed 32 | 100.00 | 27.09 | 3.26 | +5.48% [5.21, 5.72] | +7.80% | 235/78/65 |
| 7 | adaptive-concurrency | 100.48 | 27.31 | 3.29 | +5.70% [5.22, 6.22] | +8.65% | 220/63/95 |
| 8 | Vegas-style | 101.15 | 27.65 | 3.29 | +6.03% [5.56, 6.52] | +9.91% | 174/70/134 |
| 9 | Netflix Gradient2 | 109.36 | 37.29 | 5.83 | +11.34% [10.96, 11.68] | +22.14% | 230/30/118 |
| 10 | Scrapy AutoThrottle | 113.12 | 46.64 | 7.94 | +11.70% [11.37, 12.04] | +33.43% | 203/42/133 |
| 11 | Netflix AIMD | 113.18 | 39.76 | 7.61 | +12.23% [11.84, 12.62] | +31.92% | 229/15/134 |
| 12 | Fixed 64 | 113.38 | 47.83 | 5.85 | +11.76% [11.41, 12.11] | +33.86% | 193/42/143 |
| 13 | AdaptivePID | 114.59 | 40.24 | 7.66 | +12.58% [12.22, 12.95] | +36.31% | 249/6/123 |
| 14 | Botocore adaptive | 128.60 | 55.65 | 8.77 | +16.66% [16.28, 17.03] | +71.15% | 184/43/151 |

**结果随任务量变化。** Pool 在 200 项时排第 4，2,000 和 10,000 项时均排第 1。对 adaptive-concurrency 分别节时 0.86%、7.16%、9.09%。代价是平均在途增加 16.91%，P95 从 3.29 秒升到 3.47 秒。单看 Wire，Budget 排第一，Pool 排第二。单看 FIFO，Botocore 排第一，Pool 排第六。200 项拥塞场景 Pool 六次全输，平均慢 4.66%。SIP 模拟中也慢了 0.023%。

[实验方法及复现](arena/v06/README.md) · [分组排名](arena/v06/summary.csv) · [全部场景](arena/v06/scenarios.csv) · [逐场记录](arena/v06/trials.csv.gz)

## 真实下载跑分

已实测的 dev4 与 v0.6.0 调度模块逐字节一致。下表列出对 adaptive-concurrency 0.1.1 的全部 Alpaca SIP 一分钟线配对，计入重试、解析、压缩及写盘。每对的行数与文件摘要一致。

| 轮 | 每方任务 | 先运行 | Pool 秒 | adaptive 秒 | Pool 节时 | 重试 Pool / 对手 |
|---:|---:|---|---:|---:|---:|---:|
| 1 | 200 | Pool | 10.053 | 8.888 | -13.12% | 0 / 0 |
| 2 | 200 | adaptive | 8.722 | 9.212 | +5.32% | 0 / 0 |
| 3 | 2,000 | adaptive | 83.506 | 85.441 | +2.26% | 0 / 0 |
| 4 | 2,000 | Pool | 84.910 | 83.690 | -1.46% | 0 / 0 |
| 5 | 10,000 | Pool | 456.280 | 452.776 | -0.77% | 31 / 19 |

前四对直连且零重试，Pool 合计 187.1913 秒，对手 187.2306 秒，节时 **0.021%**，平均在途多 5.49%。四对都是后运行的一方更快。万项批次双方都切换了线路。保留全部五对后，Pool 用时 643.4710 秒，对手 640.0068 秒，Pool **慢 0.541%**。五对均无 HTTP 429，现有样本无法排除顺序和网络的影响。

[全部实测批次与开发版对照](arena/v06/live.csv) · [历史实验与局限](arena/v06/README.md#live-evidence)

在仓库根目录运行 `python3 -m arena.v06.report` 即可离线核对完整矩阵和排名。

<details>
<summary>v0.5.0 八方案实测存档 · 不参与本次排名</summary>

| 方案 | 万根/分 ↑ | 总耗时（秒）↓ | 各批 P95 中位数（秒）↓ | 失败尝试 |
|---|---:|---:|---:|---:|
| adaptive-concurrency | 311.45 | 58.30 | 4.347 | 0 |
| **FluxOptima v0.5.0** | **290.25** | **62.55** | **4.647** | **0** |
| Netflix Gradient2 | 278.99 | 65.08 | 6.569 | 0 |
| Fixed 32 | 275.43 | 65.92 | 5.950 | 0 |
| AdaptivePID | 267.95 | 67.76 | 8.707 | 25 |
| Netflix AIMD | 199.18 | 91.16 | 7.687 | 2 |
| Scrapy AutoThrottle | 165.48 | 109.72 | 10.464 | 17 |
| Botocore adaptive | 155.39 | 116.84 | 10.968 | 2 |

[FluxOptima v0.5.0](arena/v05/README.md) · [v0.1–v0.4](arena/v05/README.md#archives)

</details>
