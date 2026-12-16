# AXI、DRAM、Cache 与 LSQ

## AXI4 事务模型

### 请求接收与 INCR burst 拆分

LSQ 调用 `TimedMemory.request()`，后者调用 `AXI4MemoryPort.accept()`。一个外部
UID 对应一个 transaction，transaction 可包含多个 burst；outstanding 数量仍按
外部 transaction 计算。每个 burst 记录：

- 内部数值 burst ID 和接收顺序号；
- 字节地址、read/write 类型、有效字节数和数据拍数；
- 请求通道与响应通道剩余延迟；
- 已发送的数据拍数、是否已完整发送到 Ramulator2；
- DRAM 完成和 AXI 响应完成状态。

原有 Memory 地址是字地址，发送到 Ramulator2 前转换为：

```text
byte_address = word_address * access_size_bytes
```

`accept()` 将同一请求的连续字节范围拆为 INCR burst，每个 burst 最多
`max_burst_beats` 拍（AXI4 合法范围 1–256，默认 16），且不跨 4 KiB 边界。
不同请求即使地址相邻也不合并。默认 `access_size_bytes = 8`、AXI 数据宽度为
64 bit，因此普通字请求是一拍，32 B Cache 行是四拍。Cache 行请求通过
`size_bytes` 传递实际有效字节数，末尾 partial line 只请求有效字；不足一个总线
宽度的末尾字节使用一个数据拍表示。

Cache read fill 显式使用 WRAP，dirty writeback 和其他访问保持 INCR。WRAP 窗口
等于完整 Cache line，起始地址向下对齐到 AXI beat；后续地址在 line 内回绕。例如
32 B line、8 B beat、缺失地址 `0x34` 的拍地址为
`0x30 → 0x38 → 0x20 → 0x28`。WRAP 仅支持 2/4/8/16 拍，窗口必须是 2 的幂；
单拍宽总线自动退化为 INCR。`AxLEN = beats - 1`，`AxSIZE = log2(beat_bytes)`。
下层 DRAM 请求仍按 line 起始地址接收，避免越出回绕窗口。

### Outstanding 与反压

`max_outstanding_requests` 限制未完成外部事务总数，包括：

- 尚在 AXI 请求通道等待的事务；
- 已发送给 DRAM、等待完成的事务；
- DRAM 已完成、等待 R/B 响应的事务。

队列满时，`accept()` 返回失败，Cache 或 LSQ 保留请求并在后续本地周期重试。

AXI 通过 `MainMemory.send()` 将 burst 交给内存，MainMemory 再委托 Ramulator2
计时。Ramulator2 控制器缓冲区满时，该调用返回失败。读 burst 保留 AR，写 burst
保留最后一个 W 拍，并在后续 AXI 周期重试。Ramulator2 已成功接收的内部 DRAM
分片不会因重试而重复发送，也不会伪造完成。

### 通道延迟和带宽

- 每个 AXI 周期最多执行一个请求通道操作：一次 AR，或一个 AW/W 数据拍；
- 读 burst 的 AR 被下层接收后交给 MainMemory，每个写 burst 则逐周期发送 W，
  最后一拍被接收后才将整个 burst 交给 MainMemory；
- 每个 AXI 周期最多返回一个 R 数据拍或一个 B 响应；每个读 burst 返回全部 R
  拍，每个写 burst 只返回一个 B；
- 多个事务或 burst 同时就绪时按接收顺序选择；
- `request_latency_cycles` 控制 AR/AW 请求进入数据阶段的 AXI 延迟；
- `response_latency_cycles` 控制一个 burst 的全部 DRAM 分片完成后到 R/B 阶段
  之间的延迟；
- 外部 transaction 的所有 burst 都完成 AXI 响应后，`complete(uid)` 才成功。

当前将 AR 与 AW/W 合并为单端口请求能力，R 与 B 合并为单端口响应能力。
`AXI Bursts`、`AXI Burst Beats` 和 `AXI Average Burst Length` 按已接收请求统计，
其中拍数是各 burst 的额定数据拍数，不包含反压重试。

## MainMemory：数据与 DRAM 计时组合层

MainMemory 是 AXI 的唯一内存端点，持有原来的 Python `Memory` 数据存储和一个
Ramulator2 实例。其职责为：

- 通过 `__getitem__`、`__setitem__` 和 `len()` 向 Cache/TimedMemory 提供数据；
- 通过 `send()` 将 AXI burst 交给 Ramulator2，使用真实 DRAM 排队和命令时序；
- 在自己的 DRAM 时钟沿推进 Ramulator2；
- 将 Ramulator2 聚合后的 burst 完成事件转发给 AXI。

因此 AXI 不直接依赖 Ramulator2，Ramulator2 也不直接依赖 AXI，二者只通过
MainMemory 连接。

## Ramulator2 接入

### 交互式 Python 绑定

项目通过 PyPI 安装 `ramulator==2.1.1`，不依赖本地源码目录或私有
`ramulator._ramulator` 模块。`Simulation.run()` 用于一次性运行；周期级外部模拟器
使用 2.1.1 提供的公开 `ramulator.InteractiveMemory`：

- `send(request_id, address, is_write, size_bytes)`；
- `tick()`；
- `take_completions()`；
- `tck_ns()`；
- `stats` / `stats_yaml`；
- `finalize()`。

该接口已包含在官方源码和 PyPI 2.1.1 sdist 中，安装时会构建对应 C++ 绑定。

AXI 为每个 burst 分配内部递增的数值 ID，并只连接 MainMemory。
`MainMemory.send()` 调用 `Ramulator2.send()`，后者根据 DRAM transaction 大小继续分片，
并为每个分片分配独立的内部数值请求 ID。DRAM transaction 大小取
`data_payload_bytes`；未设置时使用：

```text
tx_bytes = internal_prefetch_size * channel_width / 8
```

默认 DDR4 的 `tx_bytes = 64`。一个 128 B AXI burst 因而形成两个 64 B DRAM
请求。一次 `send()` 会尽可能接收全部分片；若中途反压，重试从未接收分片继续。
只有全部分片完成后，Ramulator2 才调用一次 `MainMemory.dram_complete(burst_id)`，
再由 MainMemory 调用 `AXI4MemoryPort.dram_complete()`。Ramulator2 不直接引用 AXI。

LSQ 原始 UID、L1I/L1D 名称空间元组等外部 ID 仍由 AXI 单独映射，因此指令填充、
数据填充和写回不会互相冲突。完成回调的 `source_id` 固定为 core 0，不能填写
请求 ID；Ramulator2 将 `source_id` 用作 per-core 统计数组下标。

### 组件配置

Python 侧创建：

- `ramulator.dram.DDR4`；
- 一个或多个 `GenericDDR` controller；
- `GenericDRAM` memory system；
- `CacheLineInterleave` channel mapper；
- `External` frontend。

调度器、刷新管理器、行策略和地址映射器通过显式工厂字典选择，不使用动态属性访问。

External frontend 和 GenericDRAM 的 `clock_ratio` 均设为 1，因为真实时钟比例由 procsim 的 `Clock` 统一调度，不能在 Ramulator2 内重复换算。

### 时钟推进

MainMemory 在每个 DRAM 时钟沿调用 `Ramulator2.operate()`：

1. `InteractiveMemory.tick()`；
2. 读取本轮完成的内部 DRAM 请求 ID；
3. 聚合对应 AXI burst 的分片完成计数；
4. 全部分片完成后回调 MainMemory，再由 MainMemory 调用
   `AXI4MemoryPort.dram_complete()`；
5. AXI 开始计算该 burst 的响应通道延迟。

## L1 Cache

### 标准放置与复用范围

L1I/L1D 属于 CPU，不在 `mem/` 或 DRAM 模型内：

```text
Fetch <-> L1I --+
                +-> 共享 AXI4 -> MainMemory -> Ramulator2/DDR4
LSQ   <-> L1D --+          |
                           +-> Python Memory 数据存储
```

配置位于 `configs/default/cpu/l1i.yaml` 和 `l1d.yaml`。外部 cache-simulator 仅提供组相联映射、tag 查找和 LRU/MRU 替换语义；其批量 `read_refs`、表格显示和 CLI 未接入。异步请求、写分配、dirty 写回和取指阻塞由 procsim 实现，不增加外部包依赖。

### 组织结构

配置项包括：

- `size_bytes`、`line_size_bytes`、`associativity`；
- `access_latency_cycles`：命中查询的本地 Cache 周期；
- `mshr_entries`：并行 Cache line miss 数，L1I/L1D 默认均为 4；
- `replacement_policy`：`lru` 或 `mru`；
- L1D 的 `write_policy`：当前固定为 `write_back`；
- `frequency_mhz`（可选）：独立 Cache 时钟，省略时继承 CPU 时钟。

字地址先除以每行字数得到行号，再拆分 index、tag 和块内偏移。每行字数和组数必须是 2 的幂；相联度可为任意能整除行数的正整数。末尾不足一行的数据按有效字填充并补齐内部行存储。

### 命中、缺失与写回

每个 L1 可同时跟踪多个 CPU access，并通过有限 MSHR 跟踪 outstanding line fill；
L1I 与 L1D 可并行，其下层事务共享 AXI outstanding。

- 命中：`access_latency_cycles` 到期后完成，并更新替换状态；不等待无关 MSHR，
  因而支持 hit-under-miss；
- 不同 line 缺失：在 MSHR 容量和 AXI 反压允许时并行执行；
- 同 line 缺失：合并到已有 MSHR，只产生一次下层 fill；
- victim 冲突：同一 set 中已被 MSHR 预留的 way 不能再次选择，牺牲行立即失效，
  直到对应 fill 安装完成；
- 读缺失：从 critical beat 发起 WRAP 整行填充，load 所需全部 beat 到达后可提前
  完成，其余拍继续填 line；
- 写缺失：采用写分配，等待完整行安装后执行 Store；
- dirty 牺牲行：先完成 INCR 整行写回，再请求新行；
- clean 牺牲行：无需写回，直接填充。

MSHR 满或可用 victim way 被预留时，仅对应 miss 等待，不阻塞 Cache hit 或其他
可分配 MSHR 的 miss。

`MainMemory` 持有的 `Memory` 仍是体系结构数据真值。Store 执行时同步其数据值，同时设置 dirty；dirty 位驱动后续真实 AXI/DRAM 写回时序。Ramulator2 只提供精确延迟，不保存数据值。

### 指令取指与分支冲刷

L1I 只读并支持 MSHR/critical-word-first。当前 Fetch 自身仍只保留一个
`pending_fetch`，所以取指流没有利用多个 L1I MSHR；关键 beat 到达后即可解析指令，
其余 fill 拍在后台完成。命中可在同一 Fetch 周期继续供给多条指令。

分支误预测不取消已发送到 DRAM 的请求。原请求继续完成并可填充 L1I，但 Fetch 将失效请求的结果丢弃，再按修正后的 PC 取指，避免旧指令进入流水线或遗留完成事件阻塞端口。

## LSQ、Load/Store 与 ROB 语义

### LSQ 本地延迟

原有 `MemoryAccess.DELAY = 4` 保留，表示 LSQ/访存流水线本地处理延迟。该延迟走完后才访问 L1D：

```text
命中：LSQ 本地延迟 + L1D 查询延迟
缺失：LSQ 本地延迟 + L1D 查询延迟
      + 可选脏块写回 + AXI/DRAM 行填充
```

不再用固定 FU 延迟代替 Cache 和 DRAM 时序。

### Load

Load 的 L1D 访问被接受后设置 `memory_pending`。命中等待本地查询延迟；缺失等待可选写回和 AXI/DRAM 行填充。在 Cache 完成前：

- 指令保留在 LSQ；
- 不发布 Result；
- 对应 ROB 项保持未完成；
- 后续指令按现有 LSQ 规则继续执行或等待。

L1D 完成访问后，Load 从已安装、命中或 critical beat 已返回的 Cache 行取值并发布
Result。提前完成的 load 不取消剩余 fill，MSHR 会继续安装完整行。LSQ forwarding
的 Load 不新增 Cache/DRAM 请求，直接读取 Store 已写入的体系结构数据值。

### Store

Store 只有在 L1D 访问可完成后才执行；若发生写缺失，还需先完成可选脏块写回和新行填充。执行时：

1. 更新 Cache 行、dirty 位和体系结构 Memory 数据值；
2. 从 LSQ 删除；
3. 发布完成 Result，使 timed-memory 模式下的 ROB 项完成；
4. 执行后续 forwarding 处理。

因此 `halt` 不能越过仍在 L1D、AXI 或 DRAM 中的 Store。命中 Store 的 dirty 数据可能在程序结束时仍留在 Cache，后续冲突替换才会产生 AXI 写回。

为保持原有普通 Memory 测试语义，非 timed-memory 模式仍使用原来的立即完成行为。

### 同地址顺序和 forwarding

等待 L1D 的 Store 会把地址加入当前 LSQ 周期的阻塞地址集合，避免后续同地址访问越过未完成写操作。

Store 完成后，现有 data forwarding 逻辑可标记后续同地址 Load 为 `forwarded`。被转发的 Load 不再发送新的 Cache/DRAM 请求，直接使用已完成的 Store 数据。
