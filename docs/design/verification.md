# 统计、实现约束与验证

## IPC 与统计口径

最终统计使用：

```text
CPU cycles = Clock.n_ticks
IPC        = ROB committed instructions / Clock.n_ticks
```

AXI 和 DRAM 的 tick 只影响请求完成时间，不进入 IPC 分母。

下层 Memory 平均延迟统计 Cache 行请求从 AXI 接受到 Cache 看见响应的 CPU-cycle 差；L1D Average Latency 则包含 Cache 查询、脏块写回和填充，是完整 CPU 访问延迟：

```text
request_issue_cpu_cycle = Clock.n_ticks
request_latency         = completion_cpu_cycle - request_issue_cpu_cycle
average_latency         = sum(request_latency) / completed_request_count
```

程序结束时会输出：

- Instructions Issued/Committed；
- Cycles (CPU)；
- Instructions/Cycle (CPU)；
- Speculative Memory Order Violations，即检测并重放的推测访存违例数；
- Execution Lanes (Integer/Branch/Vector)，即三类执行单元的 lane 数；
- 标量与 Vector RegisterFile 各自的读写请求、accepted/denied、成功读取的操作数和 Bank 冲突；
- CPU/AXI/DRAM 频率；
- L1I/L1D Accesses、Hits、Misses、Hit Rate；
- L1I/L1D MSHR allocations、同 line merges、最大占用和分配停顿；
- L1D Writebacks 和完整平均访问延迟；
- Instruction Memory Reads，即 L1I 行填充数；
- Memory Reads/Writes，即 L1D 行填充/脏块写回数；
- 下层 Average Memory Latency (CPU cycles)；
- AXI Bursts、Burst Beats、Read WRAP Bursts 和平均 burst 长度，按已接收事务拆分后的额定拍数统计。

## 面向静态语言改写的约束

为避免依赖 Python 动态属性特性：

- 不使用 `hasattr()` 或 `getattr()` 探测组件接口；
- `Memory.is_timed = False`、`TimedMemory.is_timed = True`、`L1Cache.is_timed = True` 是显式能力标识；
- `Load.is_write`、`Store.is_write` 和 `CacheRequest.is_write` 显式区分事务类型；
- `MemoryAccess.forwarded` 和 `memory_pending` 在构造时初始化；
- Ramulator2 组件选择使用显式工厂映射；
- AXI 事务字段使用固定集合，后续可替换为静态结构体。

后续静态语言实现可将 `Memory`/`TimedMemory` 抽象为共同接口，将 AXI transaction 字典替换为结构体，并将工厂字典替换为枚举加 `switch` 构造。

## 结构化 Debug 日志

默认日志级别会过滤 debug 事件，不改变原有控制台和最终统计输出。传入
`--debug` 后，structlog 将事件写入 stderr；Clock 为组件事件自动绑定
`cpu_cycle` 和 `time_fs`，组件再附加 PC、指令、ROB tag、Bank、执行单元、
访存 UID 和 Cache 地址等字段。

日志覆盖 Fetch、Decode、ROB、ReservationStation、整数/分支执行单元、
BroadcastBus、LSQ、RegisterFile、L1 Cache、AXI 和 Ramulator2，包括正常流转及 Decode/ROB
反压、寄存器端口冲突、执行完成、Store-to-Load 转发、分支解析与 flush、
推测访存违例与选择性 replay、已取消请求回收、Cache hit/miss、MSHR 分配/合并、
critical beat 完成、写回和填充、AR/AW/W/R/B、INCR/WRAP burst 和 DRAM 分片聚合。
调试日志量可能很大，可用 `2>debug.log` 保存。

## 验证

### 单元测试

```sh
python3.12 -m unittest discover
```

原有 `test_inorder_execute` 使用随机指令，存在偶发顺序断言失败；在未修改的基线版本上也可复现。其余测试用于验证原功能回归。

RegisterFile 及流水线测试另外覆盖：跨 Bank 成功访问、同 Bank 原子读失败、
写端口释放后重试、同周期写后读、PC 与 GPR 端口隔离、Decode 冲突指令保留、
flush 清除等待指令，以及 ROB 写冲突时按序保留队首。MainMemory 测试覆盖 AXI
连接、数据读写、Ramulator2 请求委托、时钟推进和完成回调。AXI/Ramulator2 测试覆盖
32 B 四拍读写、最大 burst 长度拆分、4 KiB 边界、独立请求不合并、DRAM 64 B
分片、部分接收后的反压重试和全部分片聚合完成。LSQ/ROB 测试覆盖未知地址、
部分字节重叠、非重叠访问、选择性保留较老项、已取消 Cache 请求无结果回收，
以及经 L1/AXI/Ramulator2 的端到端推测访存重放。

### 多频率验证

CPU 2 GHz、AXI 1 GHz 时，四个 CPU cycles 应产生：

- 四个 CPU 组件时钟沿；
- 两个 AXI 时钟沿；
- `Clock.n_ticks == 4`。

### 端到端访存验证

```sh
python3.12 -m procsim programs/inner_product.elf --no-console-output
python3.12 -m procsim programs/vector_addition.elf --no-console-output
```

`inner_product` 覆盖大量 Load；`vector_addition` 同时覆盖 Load、Store、AXI 反压、ROB 写完成及最终数据正确性。

默认配置的一次向量加法验证得到：

- L1D：150 次访问、112 次命中、38 次缺失；
- L1I：512 次访问、509 次命中、3 次行填充；
- 默认 4 KiB L1D 无冲突脏块写回；
- 所有输出元素均为主存中的正确结果；
- IPC 以 CPU cycle 计算。

另用 64 B、16 B 行、直接映射 L1D 强制冲突替换，得到 75 次数据行填充和 24 次 AXI 写回；`bubble_sort` 同配置得到 120 次填充和 63 次写回。单元测试还覆盖 LRU/MRU、写回后重填、指令取指和末尾 partial line。

默认 4 Bank RegisterFile 下，`inner_product` 的一次验证出现 351 次成功写
请求和 50 次写请求拒绝，所有拒绝均在后续周期按序重试；`vector_addition`
保持上述 Cache 访问数量。写请求总数包含重试，因此不等于体系结构写回次数。

这些数值用于回归验证，不是固定延迟假设。改变 Cache 组织、地址序列、缓冲区大小、频率或 DRAM 时序后，结果允许变化。

## 当前边界与后续扩展

当前模型不包含：

- L2/L3、非阻塞 L1 MSHR 和单 Cache 内多个并行 miss；
- 多核、一致性协议和原子操作；
- AXI WSTRB、多 ID 乱序响应和 QoS；当前 INCR burst 已逐拍建模，但地址和数据
  通道仍采用共享单端口抽象；
- 跨时钟域同步器及亚稳态建模；同一全局事件仍按确定性顺序执行；
- Ramulator2 中的数据存储，数据正确性由 Python Memory 和 Cache 行保证。

后续可加入共享 L2、MSHR、独立 AXI ID 和乱序完成、多核端口以及更独立的 AXI
通道模型，而无需改变 IPC 的 CPU-cycle 口径。
