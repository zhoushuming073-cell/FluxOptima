<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

[English](README.md) · [实验设计与全表](arena/v02/README.md) · [逐场数据](arena/v02/trials.csv) · [MIT](LICENSE)

# FluxOptima v0.2.0

给出分页任务和各独立配额池每分钟的请求预算，调度器根据成功响应估计并发需求。多开请求带来明显排队、吞吐改善不足时，调度器会回退。

## 24 组工况，1,008 场模拟

**按 24 组工况等权汇总，相对 6 个外部控制器分别节省 3.83% 至 25.76% 的整批时间。** 参赛的是用户直接调用的默认配置。每批 12,000 页，8 类场景 × 3 档服务耗时 × 6 个配对种子 × 7 个控制器。所有批次均通过完整性、重复写入与配额检查。

![完整工况与移除拥塞后的对比](arena/v02/overview.png)

**强项是服务端已经排队、却没有返回 429 的情况。** 标准档共享拥塞下，FluxOptima 的整批耗时中位数为 479.1 秒，次名 adaptive-concurrency 为 563.1 秒，配对节省 14.84%。代价是平均在途请求从对手的 32.0 增至 40.2，P95 从 1.70 秒增至 1.86 秒。

**优势依赖工况分布。** 低延迟档有 5 个对手略快，差距都小于 1%。去掉三组共享拥塞，Gradient2 和 Botocore 反超。对 Botocore 的综合优势主要来自两次大胜，另有 10 组落后。

| 外部控制器 | 0.7× | 1.0× | 1.4× | 综合节省 | 去掉拥塞 | 胜 / 平 / 负 |
|---|---:|---:|---:|---:|---:|---:|
| adaptive-concurrency | +13.73% | +25.72% | +36.14% | **+25.76%** | +27.74% | 19 / 5 / 0 |
| Netflix Gradient2 | -0.47% | +3.70% | +8.09% | **+3.83%** | -0.27% | 4 / 17 / 3 |
| Netflix AIMD | -0.63% | +4.82% | +11.83% | **+5.48%** | +1.43% | 6 / 13 / 5 |
| AdaptivePID | -0.61% | +5.19% | +23.09% | **+9.81%** | +6.22% | 8 / 10 / 6 |
| Scrapy AutoThrottle | -0.22% | +6.39% | +12.68% | **+6.43%** | +3.03% | 10 / 12 / 2 |
| Botocore adaptive | -0.97% | +11.44% | +11.63% | **+7.55%** | -1.00% | 2 / 12 / 10 |

正值代表 FluxOptima 耗时更少。每格先取同种子耗时比的中位数，跨工况再取几何平均。胜平负按 ±1% 划分。Scrapy、Botocore 控制请求节奏，其余对手控制并发。所有项目共用派发器，虚拟时钟不计控制器自身计算开销。结果只适用于本模拟。

![全部 144 个配对比较](arena/v02/matrix.png)

## 吞吐与资源代价

| 控制器 | 整批秒数 ↓ | 百万行/分 ↑ | 请求 P95 秒 ↓ | 平均在途 ↓ | 峰值在途 | 429 总数 |
|---|---:|---:|---:|---:|---:|---:|
| FluxOptima | 583.1 | 3.636 | 3.47 | 45.89 | 80 | 36 |
| adaptive-concurrency | 805.1 | 2.780 | 3.07 | 28.88 | 37 | 36 |
| Netflix Gradient2 | 616.6 | 3.538 | 4.31 | 49.98 | 80 | 36 |
| Netflix AIMD | 633.7 | 3.502 | 4.30 | 45.80 | 80 | 36 |
| AdaptivePID | 687.0 | 3.414 | 4.26 | 43.64 | 80 | 36 |
| Scrapy AutoThrottle | 631.1 | 3.439 | 4.23 | 46.97 | 80 | 36 |
| Botocore adaptive | 667.1 | 3.477 | 4.53 | 53.50 | 80 | 36 |

前四个数值列取 24 组中位数的算术平均，P95 在每场成功请求内计算。峰值与 429 总数覆盖各自的 144 场。在途请求数反映并发占用，本轮未测 CPU、内存或电耗。

## 算法与接入

默认每秒检查一次成功请求。调整上限后，只使用新上限下发出的任务，至少观察 4 秒。按池的响应时间中位数和发出速率估算所需并发，小幅变化保持原配置。增加并发后，若延迟升高而容量估计或实测吞吐改善不足，就回退并暂缓扩张。

独立的[研究记录](https://github.com/zhoushuming073-cell/FluxOptima/tree/390bb87c3832d7be1f503dad0df0fe37c9f552ad/research/feedback)保留假设、建模、开发集修订与留出结果。快速反馈替代更多传感指标的主检验未通过，DEA 前沿筛选也未显示稳定增益。发布版直接使用可观测请求事件，无需拟合或求解线性规划。

在仓库根目录运行 `python3 -m pip install .`，也可直接复制 [fluxoptima.py](fluxoptima.py)。

```python
from fluxoptima import Scheduler

def fetch(page, group):
    # Replace with one bounded request and an idempotent write.
    rows = range(page * 50, (page + 1) * 50)
    return len(rows)

with Scheduler(limits=[200] * 8) as scheduler:
    print(scheduler.run(range(16), fetch))  # 800
```


每个配额池必须独立授权，共享限额的凭据归为同一池。回调需保证线程安全，单次只发一个请求，自行设置超时、幂等写入和断点。遇到限流抛出 `fluxoptima.Throttled(retry_after=秒数)`。默认重试两次，任务可能转到其他可用池。滚动限额与冷却状态只保留在当前实例内。

每批从每池 4 个槽位开始，最多 10 个。默认保持所有池可用，冷却时单独暂停。数据库保存最近决策快照，默认新批次重新估算。兼容旧行为可传 `classic=True`。[复现命令与完整配置](arena/v02/README.md)
