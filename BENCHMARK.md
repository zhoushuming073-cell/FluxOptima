<p align="center">
  <img src="docs/assets/fluxoptima.svg" width="100%" alt="FluxOptima — Stop guessing how many workers you need.">
</p>

[English](README.md) · [实验设计与全表](arena/v04/README.md) · [逐场数据](arena/v04/trials.csv) · [MIT](LICENSE)

# FluxOptima v0.4.0

给出分页任务和各独立配额池每分钟的请求预算，调度器根据成功响应估计并发需求。多开请求带来明显排队、吞吐改善不足时，调度器会回退。

## 慢写入下，请求 P95 下降 38.98%

与上一版默认调度器配对，在三档慢写入的 60 对模拟中，59 对请求 P95 下降。平均在途量降低 **31.85%**，整批耗时增加 **0.16%**。这个改进主要体现在减少排队。

当并发上限持续偏低时，调度器会考虑短暂加压，再退回原上限核实收益。新版先估算剩余任务能否收回试探成本，并检查响应耗时是否持续同向变化、相邻完成间隔是否紧跟写入行数。写入压力消退后，允许提前恢复调节。配额及 429 冷却独立生效。

## 写入速度恢复后，谁更快？

![两类写入场景中七个控制器的耗时和尾延迟](arena/v04/writer.png)

每批 5,000 页，20 个新种子。每个控制器在两个场景的前 90 秒派发与完成记录完全一致。写入恢复时，FluxOptima 整批耗时中位数 248.40 秒，Botocore 为 244.38 秒。两者请求 P95 分别为 3.03、7.09 秒。相对上一版，FluxOptima 第 100–180 秒的完成速率提高 9.12%。

**适用边界。** 隐藏每页行数后，慢写入 P95 的降幅从 38.98% 缩小至 11.64%。短批次减少探测后，整批耗时略增。真实磁盘、网络与 CPU 成本仍需另测。[事前条件](https://github.com/zhoushuming073-cell/FluxOptima/blob/01799d76652d5af627e23117b13c723ca6636589/research/probe_value/PROTOCOL.md) · [各项结果](arena/v04/effects.csv) · [隐藏行数的对照](arena/v04/mask_effects.csv)

## 常规跑分

24 组等权汇总，相对六个外部控制器分别节省 **3.77% 至 25.21%** 整批时间。去掉共享拥塞后，Gradient2 和 Botocore 反超。与上一版本相比，常规综合耗时增加 0.007%。

![移除拥塞后的排名变化](arena/v04/overview.png)

| 对手 | 0.7× | 1.0× | 1.4× | 综合节省 | 去掉拥塞 | 胜 / 平 / 负 |
|---|---:|---:|---:|---:|---:|---:|
| adaptive-concurrency | +13.40% | +24.52% | +36.00% | **+25.21%** | +27.17% | 19 / 5 / 0 |
| Netflix Gradient2 | -0.51% | +3.65% | +8.00% | **+3.77%** | -0.31% | 4 / 16 / 4 |
| Netflix AIMD | -0.67% | +4.89% | +11.75% | **+5.46%** | +1.40% | 6 / 13 / 5 |
| AdaptivePID | -0.66% | +5.11% | +23.01% | **+9.74%** | +6.17% | 8 / 10 / 6 |
| Scrapy AutoThrottle | -0.28% | +6.43% | +12.54% | **+6.38%** | +2.96% | 10 / 11 / 3 |
| Botocore adaptive | -1.02% | +11.41% | +11.53% | **+7.49%** | -1.05% | 2 / 11 / 11 |

沿用公开的 1,680 场固定面板。默认调度器重跑全部 240 场，对手复用 1,440 条原始记录并抽查复跑 12 条。新增两项写入实验的六个对手均重新实跑。各工况内先取配对耗时比的中位数，再跨工况取几何平均。正值代表节省，±1% 以内记平局。

![各档各场景全部对照](arena/v04/matrix.png)

## 资源使用

| 控制器 | 整批秒数 ↓ | 百万行/分 ↑ | 请求 P95 秒 ↓ | 平均在途 | 峰值在途 | 429 总数 |
|---|---:|---:|---:|---:|---:|---:|
| FluxOptima | 583.6 | 3.625 | 3.19 | 44.02 | 80 | 60 |
| adaptive-concurrency | 799.0 | 2.790 | 3.07 | 29.06 | 37 | 60 |
| Netflix Gradient2 | 616.3 | 3.528 | 4.30 | 49.96 | 80 | 60 |
| Netflix AIMD | 633.6 | 3.492 | 4.30 | 45.80 | 80 | 60 |
| AdaptivePID | 686.7 | 3.405 | 4.26 | 43.63 | 80 | 60 |
| Scrapy AutoThrottle | 630.8 | 3.431 | 4.23 | 46.98 | 80 | 60 |
| Botocore adaptive | 666.8 | 3.468 | 4.53 | 53.51 | 80 | 60 |

前四个数值列取 24 组中位数的算术平均。峰值和 429 总数按各自 240 场统计。使用统一派发器和虚拟时钟，未计入控制器自身的计算开销。

## 接入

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

每批从每池 4 个槽位开始，最多 10 个。默认保持所有池可用，冷却时单独暂停。数据库保存最近决策快照，默认新批次重新估算。兼容旧行为可传 `classic=True`。[复现命令与完整配置](arena/v04/README.md)
