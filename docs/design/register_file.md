# 标量、向量与浮点 RegisterFile

## 独立结构

`RegisterFile` 使用标量 `Register` 保存 `x0–x31` 和独立 PC；
`VectorRegisterFile` 使用独立的 `VectorRegister` 保存 `v0–v31`，每个寄存器包含
VLEN=128 对应的 4 个 32-bit lane，lane 数据统一由具名类型 `VectorValue`
承载（而不是匿名 tuple），`vle32.v`、`vadd.*`、`vse32.v` 与 ROB 写回均使用
该类型；`FpRegisterFile` 使用 `Register` 保存
`f0–f31`，每个寄存器是一个 32-bit IEEE 754 位模式。三个类没有继承关系，
也不共享存储、Bank、读写端口、仲裁状态、时钟或统计。ROB 根据 `x/v/f`
寄存器名前缀选择读写路径，FP 运算的舍入与异常标志由 `isa/fp/`（`state`/`bits`/`ops`/`dispatch`）负责。

## 配置

`register_file.yaml`、`vector_register_file.yaml` 和
`fp_register_file.yaml` 默认分别配置为：

```yaml
# register_file.yaml / vector_register_file.yaml
n_banks: 4
read_ports: 2
write_ports: 1

# fp_register_file.yaml
n_banks: 4
read_ports: 3
write_ports: 1
```

三份配置均省略 `frequency_mhz`，默认继承 CPU 时钟（`cpu.yaml`）。
如需异频，可在对应 YAML 中显式设置 `frequency_mhz` 覆盖。

三份配置使用 4 Bank 和 1 个写端口，但配置和仲裁互不影响。FP 文件每 Bank
提供 3 个读端口，因为一条 FMA 最多同时读取三个 f 源操作数。GPR/VRF/FPF
均按 `bank = register_index % n_banks` 分配。`read_ports` 和 `write_ports`
是**每个 Bank 每个 RegisterFile 本地周期**的独立端口数，不是全局端口数；
读写端口互不占用。直接构造 `RegisterFile` 时端口默认为 `None`，表示无限
带宽，以保留体系结构单元测试的便利性；处理器运行配置会显式设置有限端口。

## 仲裁与流水线语义

- **发射读**：ROB 先检查 RAT。能由 ROB 标签或已完成项提供的操作数不读
  RegisterFile；其余源操作数合并成一条原子读请求。任一 Bank 端口不足时，
  整个请求不消耗端口，Decode 保留指令并在此后周期重试，ROB 项分配、RAT
  更新和 `n_issued` 均不发生。
- **提交写**：ROB 按序尝试写队首目标寄存器。目标 Bank 无空闲写端口时，
  不写值、不删除 ROB 项、不清 RAT，也不增加 `n_committed`；后续指令不能
  越过该队首，下一周期重试。
- **PC 通路**：Fetch 和分支修正使用独立 PC，不计入 GPR Bank 的读写端口。
- **周期边界**：RegisterFile 的 `trigger()` 释放本周期端口占用。其频率可
  独立配置，仲裁窗口对应 RegisterFile 本地周期。

当前读事务在单拍内原子完成，不拆成多拍部分读取。自定义配置必须保证一条
指令可能落在同一 Bank 的同时读请求不超过该 Bank 的读端口数；标量与向量
最多两个源操作数，使用默认的两个读端口，FP 的 FMA 需要三个读端口。

下标读写接口保留给初始化、测试和独立 PC 使用；流水线 GPR 访问统一通过
`request_read()` / `request_write()`，不能绕过仲裁。

## 统计口径

统计中的 request 包含重试，accepted/denied 按完整事务计数，read operands
只统计成功读取的 GPR 操作数。bank conflicts 按发生端口不足的 Bank 计数，
因此一条跨 Bank 原子请求被拒绝时，冲突数可以大于 denied 事务数。流水线中
每次拒绝分别对应一次发射或提交停顿。
