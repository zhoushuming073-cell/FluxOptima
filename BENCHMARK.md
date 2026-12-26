<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima 自适应 API 下载调度器">
</p>

<p align="center">
  <a href="README.md"><strong>English</strong></a> &nbsp; · &nbsp;
  <a href="arena/README.md">实验报告</a> &nbsp; · &nbsp;
  <a href="arena/results/trials.csv">560 场原始数据</a> &nbsp; · &nbsp;
  <a href="arena/README.md#复现">复现实验</a> &nbsp; · &nbsp;
  <a href="LICENSE">MIT</a>
</p>

**FluxOptima 会边下载，边试出合适的并发量。** 开发者提供待下载的分页任务和每个资源池的请求额度。调度器用真实任务试探新配置，结合成功页数、写入行数和响应延迟做判断，收益不足时自动回退。

**Python 3.10+** · **运行时零外部依赖** · **实验版 v0.1.0**

## 共享服务拥塞时，七个控制器中最快

在共享后端拥塞的离线模拟中，FluxOptima 完成 12,000 页的耗时中位数为 **522 秒**。按相同任务逐组配对，较第二名 adaptive-concurrency 节省 **7.5%**，较 Netflix Gradient2 节省 **20.0%**。

![在共享服务拥塞场景下，FluxOptima 的模拟完成时间最短](arena/results/congestion.png)

本轮使用一个固定的**仅调并发**配置，对比来自五个项目的六个外部控制器。它保持八个独立资源池全部启用，从 32 并发开始，在 16 至 80 之间调整。库的默认配置还会轮测参与工作的资源池数量。要重现图中成绩，请使用[本轮实验入口](arena/run.py)。

八个场景中，FluxOptima **一次独立第一，一次并列第一，六次落后于最快对手**。

### 为什么拥塞场景值得看

这套模拟服务在超过 36 个在途请求后开始明显变慢。FluxOptima 在该场景平均有 42.3 个请求在途，Botocore 为 78.7 个。服务只表现为延迟上升，全程没有返回 HTTP 429。Botocore 的额外节流机制因此没有启动，两者出现了 **61.1%** 的最大耗时差异。

整批完成得快，也有代价。FluxOptima 的单次请求 P95 为 **4.21 秒**，第二名 adaptive-concurrency 为 **1.70 秒**。如果任务更看重单次请求延迟，后者在这项指标上更好。

## 八个场景，48 组正面对比

与功能相近的 adaptive-concurrency 相比，FluxOptima 取得 **6 胜 1 平 1 负**，综合节省时间 **20.1%**。慢响应场景的差距最大，批次耗时中位数从 1,115.5 秒降至 594.3 秒。但在同一场景里，另有四个控制器用时低于 495 秒。

![48 组配对结果。绿色为 FluxOptima 更快，橙色为对手更快。](docs/assets/peer-matrix.svg)

| 对手 | FluxOptima 最佳场景 | 最高节省 | 八场综合 | 胜 / 平 / 负 |
|---|---|---:|---:|:---:|
| adaptive-concurrency | 慢响应 | **46.7%** | **+20.1%** | 6 / 1 / 1 |
| Botocore adaptive | 服务拥塞 | **61.1%** | **+4.7%** | 1 / 1 / 6 |
| Scrapy AutoThrottle | 服务拥塞 | 21.4% | −0.7% | 1 / 1 / 6 |
| AdaptivePID | 服务拥塞 | 24.5% | −2.1% | 2 / 1 / 5 |
| Netflix AIMD | 服务拥塞 | 23.6% | −2.4% | 2 / 1 / 5 |
| Netflix Gradient2 | 服务拥塞 | 20.0% | −3.6% | 1 / 1 / 6 |

正数表示 FluxOptima 用时更短。最高节省按对手分别取八场中的最佳值。综合结果对八个场景的配对耗时比取等权几何平均，再换算为节省百分比。胜平负以未四舍五入的数据判断，差异在 ±1% 内记为平局。

### 实验怎么做

**7 个控制器 × 8 个场景 × 10 个新种子，共 560 场模拟。** 每个控制器面对相同的任务清单、请求额度和故障时刻。从冷启动到最后一页写入，预热、探索、排队、退避和重试都计时。逐页核对提交情况，检查重复、漏页、总行数和配额。

所有控制器共用同一个模拟传输与派发层。Scrapy 和 Botocore 调节请求节奏，其余控制器调节在途请求数。结果只反映这些配置在指定服务模型下的调度表现。真实网络、跨语言开销、磁盘性能和各框架的完整客户端均未计时。

| 公开材料 | 内容 |
|---|---|
| [完整技术报告](arena/README.md) | 56 组批次耗时、控制器版本与参数、服务模型和评分方法 |
| [分项指标](arena/README.md#按指标查看全部结果) | P95、吞吐量、平均与峰值在途请求数、429 次数、48 组配对区间 |
| [原始记录](arena/results/trials.csv) · [统计汇总](arena/results/summary.csv) · [对手成绩](arena/results/scores.csv) | 可下载的 CSV |
| [服务模拟器](simulation/api.py) · [控制器适配](arena/run.py) · [统计绘图](arena/report.py) | 从任务生成到结果汇总的代码 |

## 快速上手

在仓库根目录执行 `python3 -m pip install .`，也可以直接使用 [fluxoptima.py](fluxoptima.py)。

```python
from fluxoptima import Scheduler

def fetch(page, group):
    # 示例计算行数。实际接入时执行一次请求和一次幂等写入。
    return len(range(page * 50, (page + 1) * 50))

with Scheduler(limits=[200] * 8) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```

短示例用于验证派发流程，长期任务才能积累足够的调参样本。每个池代表一份独立授权的额度，共享额度的凭证应归入同一池。回调需要自行设置网络超时，遇到限流可抛出 `fluxoptima.Throttled(retry_after=秒数)`。分页游标、去重和断点恢复由调用方负责。

### 复现 560 场对照实验

参考环境为 Python 3.12 和 Java 21。安装和准备依赖需要联网，模拟运行期间无需 API 密钥。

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

只想从公开数据复算统计结果时，安装 Python 实验依赖后直接运行 `python -m arena.report` 即可。`--workers` 决定同时运行多少场实验，不影响被测控制器的并发上限。
