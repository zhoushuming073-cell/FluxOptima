# FluxOptima 外部控制器对照实验

本轮只展示 **FluxOptima 并发自调配置**。它从并发上限 32 开始，启用全部 8 个配额池，动态调整全局并发。参赛策略在运行新数据之前固定，所有场景使用同一个配置。它沿用[前一轮实现中的 ConcurrencyOnly](https://github.com/zhoushuming073-cell/FluxOptima/blob/01f9186df8cf40bd073a9833d161eb51d5d2ca00/simulation/run.py#L61-L64)，将池数轮测推迟到批次结束后。直接调用库的默认构造函数仍会轮测池数。

![相对六个外部控制器的最佳与整体耗时表现](results/scorecard.png)

## 八场整批完成时间

耗时单位为模拟秒，越低越好。每列对应一个控制器，粗体为该场景最低的中位数。图中峰值按每个对手分别选取，不能当作综合提升。

| 场景 | FluxOptima | adaptive-concurrency | Netflix Gradient2 | Netflix AIMD | AdaptivePID | Scrapy | Botocore |
|---|---:|---:|---:|---:|---:|---:|---:|
| 快速响应 | **469.6** | **469.6** | **469.6** | **469.6** | **469.6** | **469.6** | **469.6** |
| 慢响应 | 594.3 | 1,115.5 | 494.4 | 494.3 | 493.0 | 575.0 | **491.7** |
| 延迟突变 | 580.8 | 673.0 | 524.5 | 506.8 | **506.4** | 541.1 | 506.5 |
| 服务拥塞 | **522.0** | 564.2 | 651.8 | 682.1 | 691.4 | 663.4 | 1,341.8 |
| 混合快慢池 | 561.7 | 580.6 | 543.2 | 543.5 | 547.7 | 555.7 | **539.3** |
| 临时 429 | 518.4 | 747.5 | 482.9 | 482.7 | 482.5 | **482.0** | 482.0 |
| 断流恢复 | 569.2 | 988.8 | 513.0 | 512.6 | 511.2 | 516.2 | **509.5** |
| 慢写入 | 1,046.1 | 1,036.4 | 1,035.0 | 1,125.0 | 1,136.3 | **1,034.0** | **1,034.0** |

**共享服务拥塞是 FluxOptima 唯一单独排名第一的场景。** 与第二名相比，整批任务耗时减少 7.5%（配对区间 6.2%–7.6%）。但每轮 P95 的中位数由第二名的 1.70 秒升至 4.21 秒，单请求的尾部延迟更长。

**选择对手也会影响结论。** 相对最接近的批处理库 adaptive-concurrency，八场几何平均耗时比对应节省 20.1%，慢响应时最高节省 46.7%。对 Netflix Gradient2，虽然拥塞时节省 20.0%，综合耗时却多 3.6%。相对 Botocore 的 61.1% 峰值来自没有 429 信号的拥塞场景，该控制器不会在这种条件下启动额外节流，其余场景为 1 平 6 负（以 FluxOptima 为视角）。

![同一共享拥塞场景的完成时间](results/congestion.png)


[560 场原始数据](results/trials.csv) · [56 组汇总及区间](results/summary.csv) · [分对手成绩](results/scores.csv) · [控制器适配](run.py) · [统计和绘图](report.py)

## 怎么比较

- 选型依据为上轮 0–9 号种子中，八个场景整批耗时中位数的几何平均值。新实验使用 100–109 号种子，场景沿用上轮，检验同一模型下的新任务，不能证明泛化到未见过的服务类型。
- 每种策略按相同种子处理同样的 12,000 页。冷启动、预热、调参、请求、排队、限流重试、最后一页写入均计时。每页恰好成功提交一次，检查累计行数、滚动限额和最大在途数。八个独立池各 200 请求/分钟，实际发出上限 192，每池最多 10 个在途请求，总上限 80。
- 复用 [PageAPI](../simulation/api.py) 与 [统一派发器](../simulation/run.py)。场景包含快速响应、慢响应、延迟突变、共享服务拥塞、快慢资源混合、临时 429、断流后集中恢复、串行慢写入。[完整服务曲线及事件时刻](../simulation/README.md#8-种服务行为)。拥塞模型在超过 36 个在途请求后引入二次惩罚，偏向主动限制并发的控制器。
- 比赛对象是调度决策逻辑。统一使用 FluxOptima 的分配、限速、重试与等待实现，控制器代码执行时间不计入虚拟时钟。跨语言调用、真实网络、连接管理、批量合并、CPU、磁盘和整套客户端性能均未测量。对手的优化目标可能包括低延迟或服务保护，耗时排名只回答下载这批数据需要多久。
- 每个场景计算配对耗时比 r = FluxOptima 秒数 / 对手秒数，再取 10 个种子的中位数。节省时间为 100 × (1 − r)%。对每个对手单独取八个场景的最大节省值，属于事后选取的峰值。综合结果对八个场景的 r 等权取几何平均后再换算。胜平负采用 ±1% 的实用平局区间，与显著性检验无关。
- 汇总表的时间、吞吐、P95、平均及峰值在途量、429 次数分别取中位数。节省时间的 95% 区间在每个场景内有放回抽取配对种子，重算 5,000 次中位数，取百分位区间。没有对峰值选择或多重比较做校正。

## 5 个项目，6 个外部控制器

| 控制器 | 版本与调用方式 |
|---|---|
| [adaptive-concurrency](https://github.com/aarajh/adaptive-concurrency) | 0.1.1 的 Controller.observe，保留派发时的配置。分页 API 固定每请求一页，关闭批量合并。 |
| [Netflix Gradient2 与 AIMD](https://github.com/Netflix/concurrency-limits) | 从 Maven Central 加载 concurrency-limits-core 0.5.4，用 JPype 调用两个原版 Java 类的 onSample。按派发时在途量、纳秒起点和耗时反馈，429 记为 drop，AIMD 保持默认 5 秒超时。 |
| [AdaptivePID](https://github.com/subratsahu3/adaptive-pid/tree/5fc06f4d1a02adbf5b7c737d8da8967daad62b8e) | 直接使用 AdaptivePIDLimiter.try_acquire 和 release，目标延迟 4,000 毫秒，覆盖常规慢响应的量级，PID 系数沿用默认值。 |
| [Scrapy AutoThrottle](https://github.com/scrapy/scrapy) | 2.20.0，按池调用原版 AutoThrottle._adjust_delay。每池目标在途 8，起始间隔 60/192 秒，延迟范围 0–60 秒，关闭额外随机等待。 |
| [Botocore adaptive](https://github.com/boto/botocore) | 1.45.8，每池单独使用 ClientRateLimiter、RateClocker、CubicCalculator 与 TokenBucket。模拟 429 作为节流事件，用虚拟时钟执行非阻塞令牌获取。初始只受统一配额约束，遇限流后额外启用令牌桶。 |

并发控制器均从 32 开始，在 16–80 范围内调节。Scrapy 和 Botocore 输出请求节奏，没有相同的动态并发上限，使用公共上限 80，允许充分利用配额。这两项仅作为请求节流对照，不能解读为并发算法的直接排名。所有参数跨场景固定，未对各家逐项寻优。跨项目对比不代表对应厂商或项目的官方评测。

## 复现

参考环境为 CPython 3.12.16、OpenJDK 21。请从仓库根目录运行。仅安装和准备外部依赖需要联网。准备脚本从上游下载两个 JAR 与固定提交的 PID 模块，校验 SHA-256，保存在已忽略的本地目录。无需行情账户或密钥。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r arena/requirements.txt 'pytest>=8'
python -m arena.assets
python -m arena.run --workers 4
python -m arena.report
python -m pytest -q
```

`--workers` 只控制并行运行多少场独立实验。回放已发布数据并重新绘图可跳过下载 JAR、PID 和运行模拟，直接执行 `python -m arena.report`。离线比较未改动调度库的运行依赖。
