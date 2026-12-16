# procsim

[English](README.md)

`procsim` 是一个用 Python 实现的 **超标量乱序执行 RISC-V 处理器模拟器**，支持
RV32IM 整数指令集、RV32F 单精度浮点扩展以及 RVV 向量扩展的整数子集。模拟器
内置取指/解码/乱序执行/按序提交流水线、静态与动态分支预测、多 Bank 寄存器堆、
CPU 内部 L1I/L1D Cache、AXI4 总线以及基于 Ramulator2 的 DDR4 DRAM 时序模型。

![procsim 实时性能仪表盘](assets/demo.gif)

*六面板实时仪表盘：指令吞吐率、前端供给、ROB 占用、分支预测准确率、缓存命中率
与瓶颈分布。可用 `python -m procsim --no-console-output --plot-gif assets/demo.gif
programs/ipc_peak.S` 重新生成。*

## 快速开始

### 环境要求

- Python 3.12 或更高版本
- C 编译器（可选，仅用于把 `mypyc` 产物编成 C 扩展）

### 安装依赖

```sh
make install
# 等价于
python3 -m pip install -r requirements.txt
```

### 编译为 C 扩展（可选）

用 `mypyc` 把纯 Python 源码编译成 C 扩展。功能、输出与统计结果和解释执行
完全一致，两种模式下全量单元测试都通过：

```sh
pip install mypy
make mypyc
# 等价于
python3 setup.py build_ext --inplace
```

编译产物是与源文件同目录的 `.so`（已被 `.gitignore` 忽略），Python 会自动
优先导入；删除这些 `.so` 或执行 `make clean-mypyc` 即回到解释执行。

少数模块刻意不参与编译（见 `setup.py`）：`__main__`（`python -m procsim` 需要
源码）、`Clocked` 基类（用 `@mypyc_attr(allow_interpreted_subclasses=True)` 允许
测试桩以解释型子类继承）、以及 Ramulator2 桥接层（测试需要替换模块级符号，
编译后的模块无法被 monkeypatch）。

### 运行程序

`procsim` 接受静态链接的 RV32IM/RV32F/RVV ELF 可执行文件，也可直接传入 `.S`
汇编源文件由内置的 `pyrvasm` 汇编器临时汇编。指令与数据载入到单一字节寻址的
主内存中，`ebreak` 或 `ecall` 终止仿真。

```sh
# 运行已编译的 ELF
python3 -m procsim programs/fib.elf

# 直接汇编并运行 .S 源文件，临时 ELF 在仿真结束后自动删除
python3 -m procsim programs/fib.S

# 单次运行时限制 ISA，未启用的扩展指令会被当作非法指令拒绝
python3 -m procsim programs/fp_arithmetic.S --isa rv32im
```

每次运行还会把解码后的指令清单写入 `<elf>.disasm`；直接运行 `.S` 时清单写入
同目录的 `<source>.disasm`。

### 汇编示例程序

仓库 `programs/` 目录下提供了多个示例汇编源文件。可用 `make programs` 一次性
汇编全部，也可单独汇编某个文件：

```sh
make programs
# 或单独汇编
python3 -m rv_asm programs/fib.S -o programs/fib.elf
```

`pyrvasm` 汇编器支持标签、`.text`/`.data`、`.word`、`.align` 以及 `la`、`li`、
`mv`、`j`、`bnez`/`beqz` 等伪指令，覆盖 RV32IM 基本指令集、RV32F 以及已实现的
RVV 子集。它直接写出 ELF32，无需 GNU 或 LLVM 工具链。

## 命令行参数

| 参数 | 说明 |
| --- | --- |
| `PROGRAM` | RV32IM/RV32F/RVV ELF 可执行文件，或 `.S` 汇编源文件 |
| `--config` | 配置集目录，默认为 `configs/default` |
| `--isa` | 启用的扩展组，例如 `rv32imfv`，覆盖 `cpu/cpu.yaml` 中的默认值 |
| `--superscalar-width` | 每周期取指/提交的指令宽度 |
| `--capacity` | ROB 容量 |
| `--n-integer-units` | 整数执行单元数量 |
| `--n-branch-units` | 分支执行单元数量 |
| `--branch-history-table N B` | 启用 BHT 动态分支预测，`N` 项、`B` 位预测 |
| `--always-taken` | 静态预测：始终跳转 |
| `--never-taken` | 静态预测：始终不跳转 |
| `--back-taken-forward-not` | 静态预测：向后跳转、向前不跳转 |
| `--no-forwarding` | 禁用数据前递 |
| `--no-bypassing` | 禁用旁路 |
| `--step-execution` | 单步执行，每个周期等待回车 |
| `--plot` | 实时绘制 IPC 与分支预测准确率曲线 |
| `--no-console-output` | 关闭控制台输出 |
| `--debug` | 在 stderr 输出结构化调试日志 |

## 项目结构

```text
procsim/
├── cli/          命令行入口、仿真主循环与统计报告
├── config/       YAML 配置集加载
├── core/         时钟、流水线阶段、日志、寄存器原语
├── isa/          Opcode 枚举、RV32IM/RV32F/RVV 解码与语义、扩展配置
├── frontend/     取指与解码流水级
├── backend/      ROB、保留站、LSQ 与整数/向量/浮点执行单元
│   └── instructions/
│       ├── scalar/   标量运算、分支、跳转、停机与浮点指令
│       ├── memory/   标量访存指令
│       └── vector/   向量运算与访存指令
├── branch/       静态与动态分支预测器
├── cpu/          GPR/向量/浮点寄存器堆、Cache、处理器装配
├── soc/          系统时钟、AXI 端口、主内存与定时路径
├── memory/       稀疏内存、定时内存、AXI4 端口、Ramulator2
└── program/      ELF 加载与反汇编导出
```

解码后的指令与执行后端统一使用 `Opcode` 枚举分派；助记符字符串仅存在于汇编
解析与反汇编输出边界。后端指令实现按 `scalar/`、`memory/`、`vector/` 分类。

SoC 拥有时钟、AXI 端口、主内存以及定时内存路径；CPU 只拥有寄存器堆、流水线
和 L1I/L1D Cache。L1 Cache 位于 `cpu/cache/`，处于 CPU 内部、AXI 之前。

## 乱序执行

流水线基于 Tomasulo 算法，集成以下机制：

- **寄存器重命名**：ROB 的寄存器别名表追踪寄存器生产者，保留站等待带标签的
  操作数并保持按序的体系结构提交。
- **并行执行单元**：可配置数量的整数、分支、向量和浮点执行单元作为并行
  lane。静态预测器与 BHT 引导取指，误预测冲刷错误路径上的后续指令。
- **推测访存**：推测 load 可越过尚未提交的 store 执行；store 在变为非推测前
  不能修改内存。标量与 RVV 访问均按实际字节范围检查重叠，包括部分重叠以及
  地址尚不可知的情况。
- **选择性重放**：若较老 store 与已完成的较年轻推测 load 地址重叠，ROB 从该
  load 的 PC 重新取指，仅清除该 load 及其后继指令，保留较老的 ROB、执行单元、
  LSQ 与向量配置状态。已被取消但仍在 Cache/AXI 路径中的请求继续排空，不发布
  结果。
- **动态访存延迟**：L1 命中/缺失、写回、AXI 突发和 Ramulator2 状态共同决定
  访存完成延迟，而非使用固定延迟。

最终统计中包含推测内存序违例次数以及各执行 lane 数量。被重放的指令在重放前
不会被提交，因此不会虚增提交指令数。

## 指令集

处理器实现 RV32IM，使用标准 `x0`–`x31` 寄存器堆、字节寻址和 32 位回绕运算。
`x0` 硬连线为零，写入将被丢弃。

### 整数指令（RV32IM）

| 分组 | 指令 | 执行周期 |
| :-: | --- | :-: |
| 算术逻辑 | add, sub, sll, slt, sltu, xor, srl, sra, or, and | 2 |
| 立即数 | addi, slti, sltiu, xori, ori, andi, slli, srli, srai | 2 |
| 高位 | lui, auipc | 2 |
| 乘法 | mul, mulh, mulhsu, mulhu | 2 |
| 除法 | div, divu, rem, remu | 2 |
| 加载 | lb, lh, lw, lbu, lhu | 4 + L1D（+ AXI/DRAM 缺失） |
| 存储 | sb, sh, sw | 4 + L1D（+ AXI/DRAM 缺失） |
| 分支 | beq, bne, blt, bge, bltu, bgeu | 2 |
| 跳转 | jal | 1（取指重定向） |
| 跳转寄存器 | jalr | 1 + ROB 重定向 |
| 系统 | fence, ecall, ebreak | — |

`ecall` 与 `ebreak` 均会终止仿真。

### 浮点扩展（RV32F）

RV32F 单精度运算以 [`arpfloat`](https://pypi.org/project/arpfloat/) 作为 IEEE 754
参考实现。数值以 32 位位模式流经流水线，存放在独立的 `FpRegisterFile`（`f0`–`f31`）
中，拥有自己的 Bank、端口、时钟和统计，与向量寄存器堆结构对称。

| 分组 | 指令 | 执行周期 |
| :-: | --- | :-: |
| 访存 | flw, fsw | 4 + L1D（+ AXI/DRAM 缺失） |
| 算术 | fadd.s, fsub.s, fmul.s, fdiv.s, fsqrt.s | 4（除法 10，开方 14） |
| 符号/最小/最大 | fsgnj.s, fsgnjn.s, fsgnjx.s, fmin.s, fmax.s | 4 |
| 融合乘加 | fmadd.s, fmsub.s, fnmadd.s, fnmsub.s | 4 |
| 比较 | feq.s, flt.s, fle.s | 4 |
| 转换 | fcvt.w.s, fcvt.wu.s, fcvt.s.w, fcvt.s.wu, fmv.x.w, fmv.w.x, fclass.s | 4 |
| CSR | frcsr, fscsr, frrm, fsrm, frflags, fsflags, fsrmi, fsflagsi | 提交时 |

舍入模式固定为就近舍入（ties-to-even）。`rm` 字段非 0（RNE）或 7（dynamic）的
编码在解码阶段被拒绝。`fcsr` 是体系结构可见的：`fflags`（NV/DZ/OF/UF/NX）和
`frm` 存放在 ROB 中，浮点异常标志随每条结果携带并仅在该指令提交时累积，
`fr*`/`fs*` CSR 指令在提交时按程序序执行。NaN 结果规范化为 `0x7fc00000`；
`fcvt.w*.s` 对 NaN 与越界值做饱和并置位 NV。完整示例见
`programs/fp_arithmetic.S`。

```sh
python3 -m procsim programs/fp_arithmetic.S
```

### 向量扩展（RVV）

RVV 第一阶段实现整数 `e32, m1` 子集，VLEN=128（每个向量寄存器含四个 32 位
lane）。

| 分组 | 指令 |
| :-: | --- |
| 配置 | vsetvli, vsetivli, vsetvl |
| 单位步长 | vle32.v, vse32.v |
| 整数 ALU | vadd, vsub, vmul，支持 `.vv`、`.vx`、`.vi`（不含 `vmul.vi`） |
| 移动 | vmv.v.i, vmv.v.x |

当前仅支持无掩码操作。向量寄存器 `v0`–`v31` 存放在独立的 `VectorRegisterFile`
中，由若干独立的 `VectorRegister` 对象组成，其 Bank、端口、时钟与统计均与标量
寄存器堆分离。后端向量指令共享 `Vector` 基类（携带 `vl`），它也是 `VectorUnit`
保留站的能力标签。向量 ALU 在 `VectorUnit` 中执行，向量 load/store 则走现有的
LSQ 与 L1D 路径。完整示例见 `programs/vector_add.S`。

```sh
python3 -m procsim programs/vector_add.S
```

## ISA 配置

`cpu/cpu.yaml` 中的 `isa` 字段设置启用的 ISA 字符串，默认 `rv32imfv`。字母
顺序遵循 Spike 的规范顺序，用于选择 I、M、F、V 四个扩展组；来自未启用扩展的
指令在解码时会失败并报错，例如
`instruction requires the F extension, but the configured ISA is rv32im`。

命令行 `--isa rv32imf` 可对单次运行覆盖配置文件中的 ISA 字符串。仅接受已实现
的扩展组，因此像 `rv32imafdc` 这样的字符串会在启动时被拒绝，而非静默忽略
A/D/C。大小写与下划线不敏感，`RV32I_M_F` 与 `rv32imf` 等价。

## 配置系统

组件频率与参数（包括 CPU 内部的 L1I/L1D）按功能分组存放于
`configs/default/cpu/`、`configs/default/bus/` 与 `configs/default/mem/`。通过
`--config` 可选择其他配置集。报告中的周期数与 IPC 始终以 CPU 时钟为准。

### 流水线深度

`cpu/pipeline.yaml` 集中管理流水线深度：`pipeline_depth`（流水线级数）与
`stage_latency`（每级延迟周期），以及 ALU、分支、跳转、load/store、
向量、浮点的延迟（长延迟操作使用 `fp_div_latency`/`fp_sqrt_latency`）。
前端流水延迟为二者乘积，默认值与历史硬编码延迟一致，因此仅当该文件变更时时序
才会改变。L1I 命中延迟保留在 `l1i.yaml` 中，AXI/DRAM 延迟保留在内存配置中。最终
报告的 `Pipeline Depth` 行打印当前生效的深度。

### AXI 总线

`bus/axi.yaml` 中的 `max_burst_beats`（默认 16，AXI4 范围 1–256）限制单次突发
的拍数。Cache 行读填充使用关键字优先的 WRAP 突发；脏行写回使用 INCR 突发，在
配置的拍数限制与 4 KiB 边界处拆分。默认 64 位数据总线宽度下，32 字节 Cache 行
分四拍传输。每个 L1 有四个 MSHR，支持不同行的缺失并行、同行合并、命中下缺失
以及所需拍到达后提前完成 load。独立的 AXI 请求不会被合并。最终统计报告 MSHR
占用率、WRAP 突发数以及突发节省的 DRAM 事务数。

### 寄存器堆

`register_file.yaml` 配置 GPR 的 Bank 数以及每个 Bank 的读/写端口数。默认为
四个 Bank，每个 Bank 两个读端口、一个写端口。寄存器索引按 Bank 数取模映射。
分派阶段的读操作是原子的：若所需任一 Bank 已满，指令停留在 Decode 并重试。
ROB 提交时若目标 Bank 无空闲写端口则保留队首。PC 有独立通路，不占用 GPR 端口。
最终统计报告读写请求数、接受/拒绝数以及 Bank 冲突数。

## 调试日志

传入 `--debug` 可在 stderr 启用基于 [structlog](https://www.structlog.org/)
的结构化调试日志。不加该参数时调试事件被过滤，正常控制台与统计输出不受影响。

```sh
python3 -m procsim programs/fib.elf --no-console-output --debug 2>debug.log
```

日志事件包含 CPU 周期与时钟边沿时间，以及组件相关字段（PC、指令字符串、ROB
标签、寄存器/Bank、执行单元、内存 UID、Cache 地址等）。Fetch、Decode、ROB、
保留站、执行单元、广播总线、LSQ、寄存器堆、L1 Cache、AXI 与 Ramulator2 均会
发出传输、停顿、端口冲突、执行、前递、分支解析、Cache 命中/缺失、突发数据
拍、DRAM 块重试与提交等事件。

## 测试

项目使用 `unittest` 编写测试，存放于 `test/` 目录。纯 Python 与 `mypyc` 编译
两种模式下测试全量通过：

```sh
# 纯 Python
python3 -m unittest discover -s test -q

# mypyc 编译模式（先按上文编译一次）
python3 setup.py build_ext --inplace
python3 -m unittest discover -s test -q
```

CI 工作流（`.github/workflows/ci.yml`）在每次 push 到 `master`/`main` 或发起
PR 时自动运行，包括：安装依赖、字节码编译、纯 Python 单元测试、`mypyc` 构建
后的单元测试，以及 `fib.S`、`fp_arithmetic.S`、`vector_add.S` 三个 CLI 冒烟
测试。
