<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima 自适应 API 下载调度器">
</p>

[English](README.md) · [快速接入](#快速接入) · [真实下载跑分](#真实下载跑分) · [策略说明](docs/feedback-v05.md) · [MIT](LICENSE)

# FluxOptima v0.5.0

FluxOptima 为批量 API 下载分配并发。你提供任务列表、单次请求函数和每个配额池的每分钟预算，调度器决定何时发出请求、使用哪个池，以及同时保留多少个在途任务。

**Python 3.10 及以上 · 核心库仅用标准库 · [v0.5.0 发布页](https://github.com/zhoushuming073-cell/FluxOptima/releases/tag/v0.5.0)**

## 快速接入

用 Git 和 pip 安装指定版本，也可以直接复制 [fluxoptima.py](fluxoptima.py)。

```sh
python3 -m pip install "git+https://github.com/zhoushuming073-cell/FluxOptima.git@v0.5.0"
```

下面的示例在本地模拟 16 页数据，不需要密钥，也不会联网。

```python
from fluxoptima import Feedback, Scheduler

def fetch(page, pool):
    # 实际使用时，用 client[pool] 请求一页数据并幂等写入。
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200, 200], feedback=Feedback()) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

### v0.5.0 如何调整并发

**传入 `feedback=Feedback()` 启用延迟反馈。** 当大部分请求仍然很快，只有少数慢请求占住线程时，调度器可以临时增加并发。若延迟普遍上升，它会收紧并发。批次快结束时，调度器优先把剩余任务交给响应快、排队少的池。整个过程不会为了抢先完成而重复派发同一任务。

| 选项 | `Feedback()` 默认值 | 作用 |
|---|---|---|
| `fast` | `True` | 在两次常规调优之间，根据在途时长调整并发 |
| `finish` | `True` | 收尾时优先选择预计能更快完成的池 |
| `pools` | `False` | 实验选项，给响应较慢但很少出错的池增加并发 |

省略 `feedback` 时保留此前的默认策略。`classic=True` 不能和延迟反馈同时启用。[参数与诊断说明](docs/feedback-v05.md)

### 接入真实 API

- **配额管理**　支持 1 至 8 个独立授权的配额池。共享额度的凭据归入同一个池，同时遵守服务商的总限额。连续批次应复用同一个实例。滚动窗口和冷却状态仅在该实例内有效。
- **分页与写入**　池编号从 0 开始。回调需要保证线程安全，每次只发一个有超时限制的请求，幂等保存这一页，再返回非负整数行数。分页、数据校验和断点由接入程序管理。
- **错误处理**　遇到限流时抛出 `fluxoptima.Throttled(retry_after=秒数)`。受影响的池会冷却，到期后任务可由任一符合条件的池重试。每次尝试计入配额，默认最多重试两次。其他异常在工作线程结束后向外抛出。
- **运行状态**　用 `scheduler.status` 读取最近一次调度决策。可指定独立的 `database="tuning.sqlite3"` 保存快照，任务进度需要单独记录。

## 真实下载跑分

在 4 轮 Alpaca SIP 一分钟线真实下载中，**FluxOptima v0.5.0 开启延迟反馈后在八种方案中排名第二，吞吐量为 290.25 万根/分**。相对 Netflix Gradient2 的吞吐量变化为 **+4.04%**，逐轮胜出 2/4。相对固定 32 并发的变化为 **+5.38%**。

每个方案独立下载 808 个区间，共 3,026,050 根 K 线。每轮都覆盖 2025 年底纳斯达克 100 的 101 个证券代码，每个代码分别从 2016–2020 年和 2021–2025 年各抽一个区间。

本次第一名是 adaptive-concurrency，达到 311.45 万根/分。FluxOptima 四轮都落后于它，合计吞吐量低 6.81%。v0.5.0 相对 Gradient2 的吞吐量变化，按轮配对重采样得到的 95% 区间为 -1.75% 至 +13.40%。仅有四轮，无法据此断定稳定领先。

![八种方案的每分钟吞吐、各轮耗时和失败请求次数](arena/v05/comparison.svg)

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

**线路对结果的影响**　共发出 6,510 次请求，其中 46 次失败后重试成功，HTTP 429 共 0 次。图中星号标记出现过非直连状态的批次。主表保留所有配对成功的轮次。只看八种方案都全程直连且无失败的第 2 和第 4 轮，v0.5.0 相对 Gradient2 的吞吐量变化为 +7.01%，相对固定 32 为 +11.11%。与 Scrapy 对比时，吞吐量变化则从四轮合计的 +75.40% 变为这两轮的 −3.96%。

本次在一台 Mac 上依次运行短批次。每轮用相同任务、网络适配器和写入逻辑，从开始派发计时到 Parquet 分片写完。只有八种方案输出摘要一致的轮次才计入排名。网络波动与运行顺序会影响成绩，短批次的结果也不能直接外推到连续数小时的下载。

[实验设计、同行版本与配对区间](arena/v05/README.md) · [逐轮计时](arena/v05/rounds.csv) · [历史实验](arena/v05/README.md#archives)

## 离线复核

在 **main 分支** 的仓库根目录运行以下命令，使用 Python 3.10 及以上版本即可。两条命令只读取公开汇总数据，不会请求行情或消耗 API 配额。

```sh
python3 arena/v05/verify.py
python3 arena/v05/chart.py
```

本轮使用 v0.5.0 标签对应的调度代码。跑分资料在版本发布后加入主分支。[控制器测试环境和命令](arena/v05/README.md#tests)
