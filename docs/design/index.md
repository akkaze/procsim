# procsim 多时钟、Cache 与寄存器堆设计

## 目标与范围

本设计在原有 Tomasulo 风格乱序执行模拟器上加入：

- CPU 内部组件、AXI 总线和 DRAM 的独立时钟域；
- 多 Bank GPR、每 Bank 读写端口仲裁、冲突停顿和独立 PC 通路；
- CPU 内部分离的 L1I/L1D、组相联映射、LRU/MRU 替换和 L1D 写回；
- 带 outstanding 限制、请求/响应延迟和反压的 AXI4 单端口模型；
- 基于 Ramulator2 的 DDR4 控制器与器件时序；
- load/store 异步完成、LSQ 等待和 ROB 写完成跟踪；
- 推测 load、字节级内存依赖检查、内存序违例检测和选择性重放；
- 可配置整数/分支/向量执行 lane、分支预测及 ROB 按序提交；
- 统一以 CPU cycle 统计执行周期与 IPC；
- 基于 structlog 的可选结构化 debug 运行日志；
- 按功能组织的 `configs/default/{cpu,bus,mem}` 配置集。

本模型关注体系结构时序。`MainMemory` 持有 `SparseMemory` 数据存储和 Ramulator2
计时后端；Ramulator2 负责 DRAM 请求排队、地址映射、Bank/Row 状态和命令时序，
不保存模拟器中的数据值。

## 代码组织

```text
procsim/
├── cli/          命令行参数、仿真主循环与终端统计报告
├── config/       YAML 配置集加载与频率校验
├── core/         时钟、流水线阶段、日志、寄存器原语等公共基础设施
├── isa/          Opcode 枚举、RV32IM/RV32F/RVV 解码、执行语义与扩展配置
├── frontend/     取指与解码流水级
├── backend/      ROB、保留站、LSQ 与整数/向量/浮点执行单元
│   └── instructions/
│       ├── scalar/   标量运算、分支、跳转、停机与浮点指令
│       ├── memory/   标量访存指令
│       └── vector/   向量运算与访存指令
├── branch/       静态与动态分支预测器
├── cpu/          寄存器堆、CPU 流水线与 L1I/L1D
│   └── cache/    CPU 内部 L1I/L1D
├── soc/          系统时钟、AXI 端口、主内存与 TimedMemory
├── memory/       SparseMemory、TimedMemory、AXI4 端口与 Ramulator2
└── program/      ELF 加载与反汇编导出
```

L1I/L1D 位于 `cpu/cache/`，处于 CPU 内部、AXI 之前；`memory/` 只包含
主内存与总线时序模型。`cpu/processor.py` 只装配 CPU 本地组件并注册 CPU
时钟域；`soc/soc.py` 拥有时钟、AXI、主内存和 TimedMemory，再在其中实例化 CPU。
汇编由外部 `pyrvasm` 包完成，直接把 `programs/*.S` 汇编为可加载的 ELF32 文件。
解码后的指令及执行后端统一使用 `Opcode` 枚举分派；助记符字符串仅存在于
汇编器解析和反汇编输出边界，后端实现按 `scalar/`、`memory/`、`vector/` 分类。

## 流水线阶段与深度

`core/pipeline_stage.py` 中的 `PipelineStage` 只是 `Clocked` 的薄子类，
`feed()`/`full()`/`flush()` 这类接口按结构化约定由各阶段直接实现，不再是独立的
基类（保持单一继承链，便于 mypyc 生成原生类）。Decode、ROB、保留站、LSQ 和
执行单元均继承它；Fetch 是只产生指令、不接收上游 `feed()` 的生产者，因此只
继承 `Clocked`。具体延迟由各阶段的队列和 `DELAY` 决定：

```text
IF: Fetch(+L1I) 1 个握手周期
IF→ID: StageQueue  pipeline_depth - 1 级流水寄存器
ID: Decode        1 级流水
每级:              stage_latency 个周期（pipeline.yaml）
EX/MEM: RS/LSQ    按 Opcode 类别选择的执行延迟（pipeline.yaml）
WB: ROB           每周期按 width 按序提交
```

`pipeline.yaml` 中的 `pipeline_depth`、`stage_latency`、
`alu_latency`、`branch_latency`、
`jump_latency`、`load_store_latency`、`vector_latency`、`fp_latency`、
`fp_div_latency` 和 `fp_sqrt_latency` 均可配置，默认值与旧版硬编码一致。
L1I 的命中延迟仍由 `l1i.yaml` 的 `access_latency_cycles` 单独控制，DRAM
缺失延迟由 AXI/DRAM 模型决定，二者不包含在 `pipeline.yaml` 中。

## 总体结构

```mermaid
flowchart LR
    subgraph CPU_DOM["CPU 时钟域 (cpu.yaml frequency_mhz)"]
        direction TB
        FETCH["Fetch<br/>IF 阶段"]
        DECODE["Decode<br/>ID 阶段"]
        ROB["ReorderBuffer<br/>按序提交"]
        RS["ReservationStation<br/>乱序发射"]
        LSQ["LoadStoreQueue<br/>访存排队"]
        EU["执行单元<br/>Int / Branch / Vector / FP"]
        RF["寄存器堆<br/>GPR / VRF / FPR"]
        L1I["L1I Cache<br/>只读"]
        L1D["L1D Cache<br/>写回"]

        FETCH --> L1I
        FETCH --> DECODE
        DECODE --> ROB
        ROB --> RS
        RS --> EU
        ROB --> LSQ
        LSQ --> L1D
        EU --> RF
        RF --> ROB
    end

    subgraph AXI_DOM["AXI 时钟域 (cpu_freq / clock_divider)"]
        AXI["AXI4MemoryPort<br/>outstanding + 反压"]
    end

    subgraph DRAM_DOM["DRAM 时钟域 (由 timing_preset 推导)"]
        MM["MainMemory<br/>数据 + DRAM 时序"]
        SPARSE["SparseMemory<br/>字节存储"]
        RAM["Ramulator2<br/>DDR4 控制器"]
        MM --- SPARSE
        MM --- RAM
    end

    TM["TimedMemory<br/>异步请求适配"]

    L1I -. 命中直读 .-> MM
    L1D -. 命中直读 .-> MM
    L1I == miss fill ==> TM
    L1D == miss fill ==> TM
    TM == request/response ==> AXI
    AXI == burst ==> MM

    style CPU_DOM fill:#e3f2fd,stroke:#1565c0,stroke-width:2px
    style AXI_DOM fill:#fff3e0,stroke:#ef6c00,stroke-width:2px
    style DRAM_DOM fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style TM fill:#fce4ec,stroke:#c2185b,stroke-width:2px,stroke-dasharray: 5 5
    style FETCH fill:#bbdefb,stroke:#1565c0
    style L1I fill:#bbdefb,stroke:#1565c0
    style L1D fill:#bbdefb,stroke:#1565c0
    style AXI fill:#ffe0b2,stroke:#ef6c00
    style MM fill:#c8e6c9,stroke:#2e7d32
    style RAM fill:#a5d6a7,stroke:#2e7d32
    style SPARSE fill:#a5d6a7,stroke:#2e7d32
```

**图例说明**：

| 颜色/线型 | 含义 |
|---|---|
| 🔵 蓝色子图 | CPU 时钟域，所有组件默认继承 `cpu.yaml` 频率 |
| 🟠 橙色子图 | AXI 时钟域，频率 = CPU / `clock_divider` |
| 🟢 绿色子图 | DRAM 时钟域，频率由 `timing_preset` 的 tCK 推导 |
| 🔴 虚线边框 | `TimedMemory`，非时钟组件，仅做异步适配 |
| 实线箭头 | 数据/控制流 |
| 粗箭头 `==>` | 异步时序路径（经 AXI 往返 DRAM） |
| 点线 `-.->` | 同步直读路径（Cache 命中或取指） |

数据路径与时序路径由 MainMemory 组合：

- `SparseMemory`：保存体系结构可见的数据；
- `MainMemory`：连接 AXI 和数据存储，调用 Ramulator2 提供 DRAM 精确延迟；
- `L1Cache`：保存 Cache 行、tag、dirty 和替换状态，处理异步命中/缺失；
- `TimedMemory`：向 Cache 提供下层异步请求接口，并统计 CPU-cycle 延迟；
- `AXI4MemoryPort`：只连接 MainMemory，管理总线事务、outstanding 请求和响应；
- `Ramulator2`：由 MainMemory 推进 DRAM 时钟并返回完成事务 ID；
- `Clock`：按各组件频率调度 `operate()` 和 `trigger()`。

## 推测执行与内存序

ROB 的寄存器别名表将消费者连接到生产者标签，保留站与执行 lane 负责乱序
执行，最终仍由 ROB 按程序序提交。条件分支由 Fetch 预测，误预测冲刷错误路径。

LSQ 允许推测 load 越过尚不能写内存的 store，但 store 只有在转为非推测后才可
修改体系结构内存。标量和向量访问均按实际字节范围检查依赖；较早 store 准备好时，
若发现较年轻推测 load 已读取重叠地址，则从第一条违例 load 的 PC 重新取指。
ROB、保留站、执行单元和 LSQ 只清除该 load 及后继，保留较老项和向量配置状态。
已被冲刷但仍在 Cache/AXI 路径中的请求继续等待完成，随后直接回收而不发布结果。

## 分主题设计

- [配置组织与多时钟调度](configuration.md)
- [多 Bank RegisterFile](register_file.md)
- [AXI、DRAM、Cache 与 LSQ](memory_system.md)
- [性能分析与调优](performance.md)
- [统计、实现约束与验证](verification.md)
