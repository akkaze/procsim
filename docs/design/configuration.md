# 配置组织与多时钟调度

## 配置组织

默认配置根目录为 `configs/default`：

```text
configs/default/
├── cpu/
│   ├── cpu.yaml
│   ├── l1i.yaml
│   ├── l1d.yaml
│   ├── fetch.yaml
│   ├── decode.yaml
│   ├── register_file.yaml
│   ├── reservation_station.yaml
│   ├── integer_unit.yaml
│   ├── branch_unit.yaml
│   ├── load_store_queue.yaml
│   └── reorder_buffer.yaml
├── bus/
│   └── axi.yaml
└── mem/
    └── dram.yaml
```

配置文件按功能命名，而不是按实现库命名。例如 DRAM 配置使用 `dram.yaml`，Ramulator2 只是当前实现。

`procsim.config.load_config()` 依次读取 `cpu`、`bus`、`mem` 目录中的所有 YAML 文件，以文件主干名作为组件键。所有 `frequency_mhz` 和 `clock_divider` 必须是正数。

可通过以下参数选择另一套配置：

```sh
python -m procsim programs/fib.elf --config configs/default
```

新配置集必须具有相同的 `cpu`、`bus`、`mem` 目录结构。

### 时钟配置原则

CPU 频率是全局唯一的绝对参考，其余时钟域通过比例关系派生：

| 域 | 配置方式 | 默认值 | 说明 |
|---|---|---:|---|
| CPU | `cpu.yaml` 的 `frequency_mhz` | 2000 MHz | 唯一绝对频率，所有 CPU 子组件默认继承 |
| CPU 子组件 | 省略 `frequency_mhz` 即继承 CPU 频率 | 2000 MHz | L1I/L1D/Fetch/Decode/RS/ROB/LSQ/RegisterFile/执行单元 |
| AXI | `axi.yaml` 的 `clock_divider` | 2 | `axi_freq = cpu_freq / clock_divider`，默认 CPU:AXI = 2:1 |
| DRAM | `dram.yaml` 的 `timing_preset` | DDR4_2400R | 频率由器件时序表（tCK）推导，无需也不能单独配置 |

CPU 子组件若需异频运行，可在其 YAML 中显式设置 `frequency_mhz` 覆盖。

```mermaid
flowchart TB
    CPU_FREQ["cpu.yaml<br/>frequency_mhz: 2000.0<br/>唯一绝对参考"]
    CPU_FREQ -->|"省略 frequency_mhz<br/>→ 继承"| CPU_SUBS["CPU 子组件<br/>L1I / L1D / Fetch / Decode<br/>RS / ROB / LSQ / RF / EU"]
    CPU_FREQ -->|"clock_divider: 2"| AXI_FREQ["axi.yaml<br/>axi_freq = 2000 / 2 = 1000 MHz"]
    CPU_FREQ -.->|"可选覆盖"| CPU_OVERRIDE["异频子组件<br/>显式 frequency_mhz"]

    PRESET["dram.yaml<br/>timing_preset: DDR4_2400R"]
    PRESET -->|"tCK 推导"| DRAM_FREQ["DRAM 频率<br/>1000 / tCK = 1200.48 MHz"]

    style CPU_FREQ fill:#1565c0,stroke:#0d47a1,stroke-width:3px,color:#fff
    style CPU_SUBS fill:#bbdefb,stroke:#1565c0,stroke-width:2px
    style CPU_OVERRIDE fill:#e3f2fd,stroke:#1565c0,stroke-dasharray: 5 5
    style AXI_FREQ fill:#ffe0b2,stroke:#ef6c00,stroke-width:2px
    style PRESET fill:#c8e6c9,stroke:#2e7d32,stroke-width:2px
    style DRAM_FREQ fill:#a5d6a7,stroke:#2e7d32,stroke-width:2px
```

### 默认频率

| 组件 | 默认频率 | 说明 |
|---|---:|---|
| CPU 顶层 | 2000 MHz | CPU cycle 与 IPC 的基准 |
| L1I/L1D | 2000 MHz | 与 CPU 同频（继承） |
| Fetch/Decode/RS/ROB/LSQ | 2000 MHz | 与 CPU 同频（继承） |
| RegisterFile | 2000 MHz | 与 CPU 同频（继承） |
| IntegerUnit/BranchUnit/VectorUnit/FPUnit | 2000 MHz | 与 CPU 同频（继承） |
| AXI4 | 1000 MHz | `cpu_freq / clock_divider(2)` |
| DDR4 | 1200.48 MHz | 由 `DDR4_2400R` 时序预设的 tCK 推导 |
| DDR4 数据速率 | 2400 MT/s | 由 `DDR4_2400R` 时序预设决定 |

Ramulator2 返回实际 `tCK`，初始化时换算为频率并存入
`MainMemory.frequency_mhz`。若配置中提供了 `frequency_mhz`（已不推荐），
误差超过 1% 会终止模拟。

### CPU 参数

`cpu.yaml` 定义全局默认宽度、容量、执行单元数量、启用的 ISA 扩展和分支预测器。各组件 YAML 可分别定义宽度和容量。

`cpu.yaml` 的 `isa` 字段采用 Spike 风格字符串（默认 `rv32imfv`），按 i/m/f/v 选择启用的扩展组；未实现的扩展字母在启动时直接报错，禁用组的指令在取指/解码阶段按非法指令拒绝。`--isa`、`--superscalar-width`、`--capacity`、`--n-integer-units` 和 `--n-branch-units` 优先于配置文件。

### 流水线深度

`pipeline.yaml` 集中配置前端停留周期和按指令类别的执行延迟：

| 字段 | 默认 | 含义 |
|---|---:|---|
| `pipeline_depth` | 1 | 前端流水线级数（含 Decode，**不含后端执行**）：增加级数只加延迟，不降稳态吞吐 |
| `stage_latency` | 1 | 每级延迟（周期）：级每 N 拍推进一次，吞吐 = `width / N` |
| `alu_latency` | 2 | 标量 ALU、LUI/AUIPC 等 |
| `branch_latency` | 2 | 条件分支 |
| `jump_latency` | 1 | JALR |
| `load_store_latency` | 4 | 标量访存、`flw`/`fsw` 和向量访存 |
| `vector_latency` | 3 | 向量 ALU |
| `fp_latency` | 4 | 其余浮点运算 |
| `fp_div_latency` | 10 | `fdiv.s` |
| `fp_sqrt_latency` | 14 | `fsqrt.s` |

```mermaid
flowchart LR
    IF["IF<br/>1 cycle<br/>L1I 命中"] --> ID["ID<br/>pipeline_depth × stage_latency"]
    ID --> DISPATCH["Dispatch<br/>ROB/RS 分配"]
    DISPATCH --> EX["执行延迟<br/>按 Opcode 类别"]
    EX --> WB["WB<br/>ROB 按序提交"]

    subgraph LATENCIES["PipelineTiming.instruction_delay(op)"]
        ALU["alu_latency = 2"]
        BR["branch_latency = 2"]
        JMP["jump_latency = 1"]
        LS["load_store_latency = 4"]
        VEC["vector_latency = 3"]
        FP["fp_latency = 4"]
        FPDIV["fp_div_latency = 10"]
        FPSQRT["fp_sqrt_latency = 14"]
    end

    DISPATCH -. 选其一 .-> ALU
    DISPATCH -. 选其一 .-> BR
    DISPATCH -. 选其一 .-> JMP
    DISPATCH -. 选其一 .-> LS
    DISPATCH -. 选其一 .-> VEC
    DISPATCH -. 选其一 .-> FP
    DISPATCH -. 选其一 .-> FPDIV
    DISPATCH -. 选其一 .-> FPSQRT

    style IF fill:#e3f2fd,stroke:#1565c0
    style ID fill:#e3f2fd,stroke:#1565c0
    style DISPATCH fill:#fff3e0,stroke:#ef6c00
    style WB fill:#e8f5e9,stroke:#2e7d32
    style LATENCIES fill:#f5f5f5,stroke:#757575
    style ALU fill:#fff,stroke:#1565c0
    style BR fill:#fff,stroke:#1565c0
    style JMP fill:#fff,stroke:#1565c0
    style LS fill:#fff,stroke:#1565c0
    style VEC fill:#fff,stroke:#1565c0
    style FP fill:#fff,stroke:#1565c0
    style FPDIV fill:#ffcdd2,stroke:#c62828
    style FPSQRT fill:#ffcdd2,stroke:#c62828
```

IF 阶段固定为 1 个握手周期，其 L1I 命中延迟由 `l1i.yaml` 的
`access_latency_cycles` 控制；WB 为 ROB 每周期按 `width` 按序提交。因此一条
ALU 指令的最小寿命约为
`1 + pipeline_depth * stage_latency + alu_latency` 个 CPU 周期。
前端流水延迟是两者的乘积：`pipeline_depth` 是流水线级数，不同指令可同时占用
不同级，因此增加级数只增加延迟、不降低稳态吞吐；`stage_latency` 是每级延迟，
决定流水线每多少拍推进一次，吞吐相应降为每 `stage_latency` 拍 `width` 条。
所有值必须是 ≥1 的整数，修改后只改变时序，不改变体系结构结果。终端报告的
`Pipeline` 行显示级数 × 每级周期 = 延迟，`Pipeline Depth` 行显示当前生效的
各阶段值。`pipeline_depth` 统计包含 Decode 在内的前端流水级数：处理器在
Fetch 与 Decode 之间插入 `pipeline_depth - 1` 级流水寄存器，Decode 固定 1 级；
IF/EX/MEM/WB 仍由缓存延迟、执行延迟和提交宽度建模。

**`pipeline_depth` 不是性能杠杆。** 它只影响前端填充延迟与分支/JALR 恢复
（flush 后需重新填充 `pipeline_depth × stage_latency` 拍），对稳态 IPC 几乎无影响：
实测 `pipeline_depth` 从 1 调到 5，长程序 IPC 变化 <1%，短程序因启动占比略降。
它与后端执行单元是否流水化是正交的两个维度——`pipeline_depth` 决定指令**到达后端
的延迟**，而 `alu_latency`/`fp_latency` 等执行延迟配合执行单元的流水化模型决定
后端**每拍能消化多少指令**。要提升稳态 IPC，应调整 ROB/RS 容量、MSHR 或执行单元，
而非加深前端级数。

多 Bank RegisterFile 的专用配置和仲裁语义见 [register_file.md](register_file.md)。

### 分支预测器

`cpu.yaml` 的 `branch_predictor` 选择预测算法：

| 字段 | 默认 | 含义 |
|---|---:|---|
| `type` | `bht` | `bht` 为 PC 取模索引的双模态计数器表；`gshare` 为 PC 与全局历史异或索引 |
| `n_entries` | 256 | 计数器表项数 |
| `n_prediction_bits` | 2 | 每个饱和计数器的位数 |
| `history_bits` | 8 | `gshare` 全局历史寄存器宽度 |

命令行 `--branch-history-table`、`--always-taken`、`--never-taken` 和
`--back-taken-forward-not` 优先于配置，且只能选择 BHT/静态预测器。

### 取指与访存优化开关

以下开关均为默认开启，可独立关闭以复现基线性能：

| 配置 | 默认 | 作用 |
|---|---:|---|
| `l1i.yaml` 的 `line_size_bytes` | 64 | 指令行大小：一行 16 条指令，减少冷启动行填充次数 |
| `fetch.yaml` 的 `outstanding_requests` | 4 | 同时在途的 L1I 取指请求数：多个 MSHR 请求可重叠，冷 miss 不再逐条串行 |
| `fetch.yaml` 的 `prefetch_next_line` | `true` | 取到新行时预取下一行，顺序代码跨行时直接命中 |
| `load_store_queue.yaml` 的 `data_forwarding` | `true` | 冒险的 Store 把源操作数直接转发给更年轻的 Load，无需等待 Store 提交或访问内存 |
| `cpu.yaml` 的 `bottleneck_analysis` | `true` | 每周期采样主导停顿原因，并在报告末尾输出瓶颈直方图 |

关闭示例（复现未优化基线）：

```yaml
# fetch.yaml
outstanding_requests: 1
prefetch_next_line: false
```

```yaml
# l1i.yaml
line_size_bytes: 32
```

### 瓶颈分析

`BottleneckProfiler` 在 CPU 时钟上最后注册，每周期读取 ROB、Fetch 和 LSQ
的停顿信号，把该周期归因到一个主导原因：

| 原因 | 含义 |
|---|---|
| `Branch mispredict flush` | 该周期发生了分支误预测冲刷 |
| `Instruction fetch (L1I miss/bandwidth)` | 取指单元在等待 L1I 请求完成 |
| `Front end full (decode/ROB back-pressure)` | Decode 或 ROB 满导致取指停顿 |
| `Backend execution latency (operands/precision)` | ROB 头指令未执行完（等待操作数或执行单元） |
| `In-order commit waiting (speculative/control head)` | ROB 头已执行完但在等待控制指令解析或投机位清除 |
| `Memory-order replay` | 访存顺序违例回放 |
| `Pipeline fill/drain and other` | 流水线填充/排空 |
| `Committed at capacity (not a stall)` | 该周期按宽度提交，不是停顿 |

报告同时输出取指/提交指令数与投机倍数、误预测冲刷次数、访存回放次数和
Store-to-Load 转发次数。


## 多时钟调度

### 时间单位

`Clock` 使用整数飞秒作为全局时间单位：

```text
component_period_fs = round(1,000,000,000 / frequency_mhz)
```

CPU 每次调用 `Clock.tick()` 前进一个 CPU 周期。`Clock.n_ticks` 只统计这一 CPU 周期数，不统计 AXI 或 DRAM 的 tick 数。

### 调度算法

每个注册组件维护：

- 时钟周期 `period`；
- 下一个时钟沿 `next_edge`。

一次 CPU tick 的目标时间为：

```text
target = current_time + cpu_period
```

调度器执行所有满足 `next_edge < target` 的事件。位于 CPU 周期结束边界上的事件留到下一次 CPU tick，防止同一个 CPU 周期被重复执行。

同一时刻有多个组件到期时：

1. 先调用所有到期组件的 `operate()`；
2. 再调用所有到期组件的 `trigger()`；
3. 推进这些组件的 `next_edge`。

这保留了原模拟器的两阶段提交语义，同时允许不同频率组件在同一个全局时间轴上运行。

### 注册顺序

AXI 先于 MainMemory 注册，MainMemory 在自己的时钟沿内部推进 Ramulator2。二者在同一时刻到期时，AXI 先处理请求和响应，DRAM 随后 tick 并产生新完成事件。因此新的 DRAM 完成事件从后续 AXI 时钟沿开始响应延迟，不会在同一个事件中被无条件提前返回。
