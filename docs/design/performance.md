# 性能分析与调优

本文解释 procsim 的 IPC 由什么决定、如何用内置工具定位瓶颈、以及各配置
杠杆的作用。所有数字均可用仓库内的程序复现。

## IPC 瓶颈模型

一条指令的寿命是 `IF → ID → Dispatch → EX/MEM → WB`，但**稳态 IPC** 取决于
这条链上最窄的一环，而非任何单点的延迟。把整条链分成三个检查点：

| 检查点 | 决定因素 | 对应配置 |
|---|---|---|
| 前端供给 | 每拍能取指/译码多少条 | `superscalar_width`、`fetch.outstanding_requests`、`l1i` |
| 在飞窗口 | 能同时容纳多少条未提交指令 | `reorder_buffer.capacity`、`reservation_station.capacity` |
| 后端消化 | 每拍能执行/提交多少条 | 执行单元数量与是否流水化、`*_latency` |

任一环节跟不上，IPC 就被它钳住。存储器是横切因素：85 拍量级的 DRAM 缺失
延迟若不能被 Cache/MSHR/预取掩盖，会直接反映到前两个检查点上。

## 宽度、级数与在飞指令数

**发射宽度 ≠ 流水线级数，二者没有公式约束。** 经典对照：单发 5 级
（ARM7）、双发 8 级（Cortex-A7）、三发 15+ 级（Cortex-A15）。宽发射常配
深流水，是工程约束（前端带宽、hazard 复杂度、时序）逼的，不是公式逼的。

**在飞指令数由重命名资源决定，不是 `宽度 × 级数`。**

```
在飞容量 = min(ROB capacity, RS capacity)     # 乱序机器
           （顺序流水线才近似 宽度 × 级数）
```

procsim 默认 `min(32, 32) = 32` 条，按实测 3.27 IPC 折算只够约 9.8 拍的
工作量。

### 为什么前端级数对 IPC 影响微乎其微

`pipeline_depth` 只建模前端（Fetch→StageQueue→Decode），它增加的是
**延迟**，不是**吞吐**。每加一级，稳态下每拍仍流出一组指令：

```text
浅前端（2 级）：                深前端（4 级）：
拍:  1   2   3   4   5          拍:  1   2   3   4   5   6   7
IF  [A] [B] [C] [D] [E]         IF  [A] [B] [C] [D] [E] [F]
ID      [A] [B] [C] [D]         ID1     [A] [B] [C] [D] [E]
提交        [A] [B] [C]         ID2         [A] [B] [C] [D]
                                ID3             [A] [B] [C]
                                提交                [A] [B]
     第3拍起每拍一组                     第5拍起每拍一组（吞吐相同）
```

IPC = 提交指令数 / 总周期数，长程序里启动填充的几拍被摊薄到可忽略；乱序
ROB 又把前端延迟进一步掩盖（只要 ROB 不空，后端就满负荷）。级数唯一放大
的是 flush 后的重新填充，但那是 `ROB 排空（大头）+ 前端重填（零头）`。

实测 `pipeline_depth` 从 1 调到 5：长程序 IPC 变化 <1%，短程序略降。

> 注意区分 `pipeline_depth`（级数，每拍仍推进）与 `stage_latency`（每级 N
> 拍才推进一次）。真正影响前端吞吐的是后者，它把供给降为 `width / N`。

## 实测瓶颈数据

默认配置（4 宽、ROB 32、4 整数单元、`alu_latency=2`）：

| 程序 | 周期 | IPC | 主导瓶颈 |
|---|---:|---:|---|
| `ipc_peak.S`（刻意打满） | 9493 | 3.27 | 73.7% 满宽提交，已达上限附近 |
| 纯 ALU 循环（流水化后） | — | 3.24 | 前端/ROB 反压 21.5% |
| `bubble_sort.S` | 527 | 0.48 | 后端执行延迟 + 按序提交等待 |
| `dancing_branch.S` | 716 | 0.74 | ROB 头部分支未执行完（单分支单元） |
| `fib.S` | 131 | 0.42 | L1I 冷 miss（DRAM 冷启动） |

执行单元流水化前，纯 ALU 循环只有 2.05 IPC——因为 4 个非流水单元 ×
`alu_latency=2` 只能每 2 拍出一条。流水化后（见下）提升到 3.24。

## 执行单元流水化模型

`IntegerUnit`（以及继承它的 `FpUnit`、`VectorUnit`）是**流水化**执行单元：
每拍可接收一条新指令，结果在 `DELAY` 拍后发布，稳态每拍产出一个结果。

### 多条在飞指令如何表示

单元内不是单个指令槽，而是维护列表 `current`，每个元素是
`_PipelineEntry(instruction, remaining)`：

- `remaining`：这条指令还要几拍才出结果，每拍 `trigger` 时递减；
- 多条指令各自独立倒计时，因此列表里可同时存在处于不同阶段的指令。

稳态时列表长度恰好等于 `DELAY`——延迟几拍就有几条在飞，等价于一条
`DELAY` 级流水线，每拍进一条、出一条。`remaining` 大的是刚进入的级，
`remaining = 0` 的是即将完成的最后一级。

### `stage` 属性

`_PipelineEntry.stage`（只读）显式给出指令当前所处的流水级：

```text
stage = DELAY - remaining        # 1 起编号
入队:  remaining = DELAY - 1  -> 第 1 级
完成:  remaining = 0          -> 第 DELAY 级
```

`feed` / `execute` 的 debug 日志都带 `stage` 字段，可直接读出指令所处
流水级。例如 `DELAY=2` 时：

```text
cycle=82  integer_unit.feed     stage=1  tag=ROB0
cycle=84  integer_unit.execute  stage=2  tag=ROB0
```

同一拍若有多条日志、其 `stage` 不同，即对应不同的在飞流水级。

## 调优杠杆

按对稳态 IPC 的影响力排序：

1. **执行单元流水化**：`IntegerUnit` 已改为流水模型，每拍可接一条新指令，
   结果在 `DELAY` 拍后发布；`FpUnit`、`VectorUnit` 继承同一基类自动流水化。
   这是把纯 ALU 从 2 IPC 上限解放出来的关键。
2. **ROB / RS 容量**：`reorder_buffer.capacity`、`reservation_station.capacity`。
   流水化后瓶颈转移到前端/ROB 反压，加大容量可继续逼近宽度上限。
3. **MSHR 与预取**：`l1i/l1d.mshr_entries`、`fetch.outstanding_requests`、
   `fetch.prefetch_next_line`。用 Little's law 估算需求：

   ```
   需要在飞 miss 数 = 目标 IPC × 每指令访存比例 × 平均 miss 延迟
   ipc_peak:  3.27 × 0.226 × 85 ≈ 63   （当前 MSHR=4，远不够藏冷 miss）
   ```

   ROB 不可能藏住 85 拍（需 `4 × 85 = 340` 项），所以长延迟只能靠
   Cache/MSHR/预取，不能靠加深流水线或加大 ROB。
4. **执行单元数量**：`n_integer_units`、`n_branch_units` 等。例如
   `dancing_branch` 把 `n_branch_units` 调到 2，IPC 0.74 → 0.83。

不要指望调 `pipeline_depth` 提升 IPC（见上）。

## 实时仪表盘 `--plot`

```
python -m procsim programs/bubble_sort.S --plot
```

`procsim/cli/live_plot.py` 提供 2×3 六面板实时仪表盘，每拍采样、每 25 拍
重绘一次（避免逐拍渲染拖慢仿真），时间序列面板用滑动窗口（默认 200 拍）：

| 面板 | 内容 | 看什么 |
|---|---|---|
| Instruction throughput | 窗口 IPC（实线）+ 累计平均（虚线） | 稳态是否贴近宽度上限 |
| Front-end supply | 每拍取指条数 | 前端是否喂得饱后端 |
| ROB in-flight occupancy | 当前在飞指令数 / 容量 | 窗口是否常满（反压）或常空（饿死） |
| Branch prediction accuracy | 窗口分支预测准确率 | 误预测是否拖累 |
| Cache hit rate | L1I / L1D 窗口命中率 | 存储器是否成为瓶颈 |
| Bottleneck distribution | 累计瓶颈直方图（横向条形） | 主导限制因素随时间的转移 |

直方图中灰色条 `at capacity` 表示该拍满宽提交（非停顿），蓝色条为各类
真实停顿。仿真结束后窗口保留最后一帧。

无显示器环境（如 CI）可用 `MPLBACKEND=Agg` 运行；实时窗口需要交互式后端。

### 保存为 GIF 动画：`--plot-gif`

```bash
python -m procsim programs/bubble_sort.S --plot-gif perf.gif --no-console-output
```

把仪表盘的演化过程录成 GIF，便于分享或事后回看。与 `--plot` 的区别：

- `--plot`：弹窗实时显示（需交互后端）
- `--plot-gif PATH`：只录制并保存 GIF，**不弹窗**（headless 友好，配合
  `MPLBACKEND=Agg` 可在 CI 用）
- 两者同给：弹窗 + 同时录制

实现上每次重绘抓一帧、缩放到 900×450，帧数上限 100；超过上限时把帧
列表抽稀一半并把抓取间隔翻倍，保证长仿真的 GIF 有界且均匀覆盖整个时间轴。
每帧时长 90 ms。保存路径会在报告末尾以 `Performance GIF:` 打印。

需要 Pillow（随 matplotlib 一起安装）。

## 性能跟踪文件（默认输出）

**无论是否加 `--plot`，每次仿真都会把逐周期性能追踪写成 CSV**：
`<program>.trace.csv`（与 `.disasm` 同目录，已被 `.gitignore` 忽略）。报告
末尾打印 `Performance Trace: <path>`。

采样器是 `core/tracing/trace.py` 的 `PerformanceTracer`，注册在时钟上、瓶颈分析器
之后，因此每行精确对应当拍状态；`--plot` 的仪表盘只是读取同一份数据做
可视化。列含义：

| 列 | 含义 |
|---|---|
| `cycle` | CPU 周期 |
| `committed` / `fetched` | 当拍提交 / 取指的指令条数（增量） |
| `rob_occupancy` | 当拍 ROB 在飞指令数 |
| `branch_correct` / `branch_incorrect` | 当拍分支预测对 / 错（增量） |
| `l1i_accesses` / `l1i_hits` | 当拍 L1I 访问 / 命中（增量） |
| `l1d_accesses` / `l1d_hits` | 当拍 L1D 访问 / 命中（增量） |
| `bottleneck` | 当拍主导瓶颈原因（见下节字段） |

无显示器时可直接对该 CSV 做事后分析，例如用 pandas 画滑动平均 IPC、
ROB 占用随时间的曲线，或统计各瓶颈原因的占比。

## 瓶颈报告解读

每次仿真结束打印 `Bottleneck Analysis`，把每个 CPU 周期归因到主导限制
因素（采样器 `core/tracing/bottleneck.py` 注册在时钟最后，观察各组件当拍状态）：

| 字段 | 含义 |
|---|---|
| `Committed at capacity` | 该拍满宽提交，是有效吞吐而非停顿 |
| `Instruction fetch` | 取指被 L1I miss / 带宽卡住 |
| `Front end full` | Decode/ROB 反压，前端喂不进 |
| `Backend execution latency` | 操作数未就绪或执行单元未出结果 |
| `In-order commit waiting` | ROB 头部是未决的推测/控制指令 |
| `Memory-order replay` | 内存序违例触发的选择性重放 |
| `Branch mispredict flush` | 误预测冲刷 |
| `Pipeline fill/drain` | 填充、排空及其余周期 |

报告同时给出 `Fetched/Committed` 投机倍数（>1 说明有较多错误路径工作）、
误预测冲刷次数、内存序重放次数和 Store-to-Load 转发次数。

## 相关文档

- [配置组织与多时钟调度](configuration.md)
- [统计、实现约束与验证](verification.md)
